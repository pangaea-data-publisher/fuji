# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import asyncio
import io
import json
import re
import threading
import traceback
import urllib.parse

import rdflib
import rdflib.collection
from idutils import is_url
from lxml import etree
from rdflib import RDFS, SKOS, Namespace
from rdflib.namespace import (
    DC,
    DCTERMS,
    FOAF,
    RDF,
    SDO,  # schema.org
)

from fuji_server.helper.coverage_helper import CoverageHelper
from fuji_server.helper.identifier_helper import IdentifierHelper
from fuji_server.helper.metadata_collector import (
    EVIDENCE_DECLARED,
    EVIDENCE_ROOT,
    EVIDENCE_SECONDARY,
    MetaDataCollector,
    MetadataFormats,
    MetadataSources,
)
from fuji_server.helper.metadata_mapper import Mapper
from fuji_server.helper.mime_helper import TYPES_WITHOUT_FAMILY, normalize_content_type
from fuji_server.helper.preprocessor import Preprocessor
from fuji_server.helper.request_helper import AcceptTypes, RequestHelper

# Croissant, schema.org extension for ML datasets (mlcommons.org)
CROISSANT = Namespace("http://mlcommons.org/croissant/")
# schema.org with http (rdflib's SDO is https)
SCHEMA_HTTP = Namespace("http://schema.org/")
# conformsTo is no schema.org term (rdflib's closed SDO namespace warns), but JSON-LD with the schema.org
# context (@vocab) maps "conformsTo" to it
SCHEMA_CONFORMS_TO = rdflib.URIRef("https://schema.org/conformsTo")

# upper limit of remote DCAT distribution descriptions retrieved per graph
MAX_REMOTE_DCAT_DISTRIBUTIONS = 10
DCAT_NS = Namespace("http://www.w3.org/ns/dcat#")
OWL_NS = Namespace("http://www.w3.org/2002/07/owl#")
# vocabularies as a whole (see get_ontology_metadata): treated like a schema.org CreativeWork (DefinedTermSet)
ONTOLOGY_TYPES = frozenset({OWL_NS.Ontology, SKOS.ConceptScheme, SKOS.Collection})
# OWL axioms with a list of classes or properties
SCHEMA_LIST_PREDICATES = frozenset(
    {
        OWL_NS.unionOf,
        OWL_NS.intersectionOf,
        OWL_NS.disjointUnionOf,
        OWL_NS.members,
        OWL_NS.propertyChainAxiom,
        OWL_NS.hasKey,
    }
)
# their objects name types, the schemas used or the classes and properties an ontology is built on (axioms),
# they are no values from a vocabulary
SCHEMA_PREDICATES = frozenset(
    {
        RDF.type,
        RDFS.isDefinedBy,
        DCTERMS.conformsTo,
        SCHEMA_CONFORMS_TO,
        SCHEMA_HTTP.conformsTo,
        OWL_NS.imports,
        rdflib.URIRef("http://rdfs.org/ns/void#vocabulary"),
        SCHEMA_HTTP.additionalType,
        rdflib.URIRef("https://schema.org/additionalType"),
        RDFS.subClassOf,
        RDFS.subPropertyOf,
        RDFS.domain,
        RDFS.range,
        OWL_NS.equivalentClass,
        OWL_NS.equivalentProperty,
        OWL_NS.disjointWith,
        OWL_NS.propertyDisjointWith,
        OWL_NS.complementOf,
        OWL_NS.inverseOf,
        OWL_NS.onProperty,
        OWL_NS.onClass,
        OWL_NS.onDataRange,
        OWL_NS.onDatatype,
        OWL_NS.allValuesFrom,
        OWL_NS.someValuesFrom,
    }
)


def _rdflib_format(content_type):
    """rdflib parser name for a response content type."""
    ct = str(content_type or "").lower()
    if "json" in ct:
        return "json-ld"
    if "n-triples" in ct:
        return "nt"
    if "n-quads" in ct:
        return "nquads"
    if "turtle" in ct or "ttl" in ct or "n3" in ct:
        return "turtle"
    return "xml"


RDF_XML_ROOT = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}RDF"


def _is_rdf_xml(content_type, content):
    """True if XML content (e.g. served as application/xml) is RDF/XML, decided by its root element only."""
    if not content or "xml" not in str(content_type or ""):
        return False
    data = content if isinstance(content, bytes) else str(content).encode("utf-8")
    try:
        for _event, element in etree.iterparse(
            io.BytesIO(data), events=("start",), recover=True, resolve_entities=False, no_network=True
        ):
            return element.tag == RDF_XML_ROOT
    except etree.Error:
        return False
    return False


def _mime_types(*accept_types):
    """Mime types (without q-values) of the given AcceptTypes members."""
    return [t.strip().split(";", 1)[0] for at in accept_types for t in at.value.split(",") if t.strip()]


class MetaDataCollectorRdf(MetaDataCollector):
    """
    A class to collect the metadata given the Resource Description Framework (RDF) graph. This class is child class of MetadataCollector.

    ...

    Attributes
    ----------
    source_name : str
        Source name of metadata
    target_url : str
        Target URL of the metadata
    content_type : str
        Content type of HTTP response
    rdf_graph : rdflib.ConjunctiveGraph
        An object of RDF graph

    Methods
    --------
    parse_metadata()
        Method to parse the metadata given RDF graph
    get_default_metadata(g)
        Method to get the default metadata given RDF graph
    get_metadata(g, item, type='Dataset')
        Method to get the core metadata in RDF graph
    get_ontology_metadata(graph)
        Method to get ontology by matching the type of IRI into OWL or SKOS class in the RDF graph
    get_dcat_metadata(graph)
        Method to get Data Catalog(DCAT) metadata in RDF graph
    get_content_type()
        Method to get the content type attribute in the class
    get_metadata_from_graph(g)
        Method to get all metadata from a graph object
    """

    target_url = None
    SCHEMA_ORG_CONTEXT = Preprocessor.get_schema_org_context()
    SCHEMA_ORG_CREATIVEWORKS = Preprocessor.get_schema_org_creativeworks()

    def __init__(
        self, loggerinst, target_url=None, source=None, json_ld_content=None, pref_mime_type=None, response=None
    ):
        """
        Parameters
        ----------
        source : str
            Source of metadata
        loggerinst : logging.Logger
            Logger instance
        target_url : str
            Target URL
        rdf_graph : rdflib.ConjunctiveGraph, optional
            RDF graph, default=None
        response : ResponseData, optional
            response retrieved already from target_url (e.g. by the XML collector, which found RDF/XML behind
            a typed link): parsed instead of requesting target_url again
        """
        super().__init__(logger=loggerinst)

        self.target_url = target_url
        self.resolved_url = target_url
        self.content_type = None
        self.source_name = source
        self.main_entity_format = str(RDF)  # the main enties format e.g. dcat:Dataset => DCAT etc..
        self.metadata_format = MetadataFormats.RDF
        if self.source_name == MetadataSources.RDFA_EMBEDDED:
            self.metadata_format = MetadataFormats.RDFA
        self.json_ld_content = json_ld_content
        # JSON-LD @context: context URLs and @vocab (root evidence), prefix mappings (secondary evidence)
        self.jsonld_context_root = []
        self.jsonld_context_terms = []
        self._main_entity_cache = (None, None)  # (graph, result of get_main_entity)
        self.accept_type = AcceptTypes.rdf
        self.pref_mime_type = pref_mime_type
        # remote DCAT distribution descriptions, retrieved in parse_metadata() before the graph is evaluated:
        # {distribution URI: rdflib.Graph or None if retrieval/parsing failed}
        self.remote_dcat_distributions = {}
        self.preloaded_response = response

    @staticmethod
    def _schema_list_nodes(graph):
        """Nodes of the RDF lists of OWL axioms, e.g. rdfs:domain [ owl:unionOf (bf:Work bf:Instance) ]"""
        nodes = set()
        pending = [node for predicate in SCHEMA_LIST_PREDICATES for node in graph.objects(None, predicate)]
        while pending:
            node = pending.pop()
            if node not in nodes and node != RDF.nil:
                nodes.add(node)
                pending.extend(graph.objects(node, RDF.rest))
        return nodes

    def getAllURIS(self, graph):
        """URIs of the objects -> (values of properties, others: types, axioms and the schemas the metadata conform
        to)"""
        values, others = set(), set()
        schema_list_nodes = self._schema_list_nodes(graph)
        for subject, predicate, link in graph:
            if isinstance(link, rdflib.term.URIRef):
                is_schema = predicate in SCHEMA_PREDICATES or (predicate == RDF.first and subject in schema_list_nodes)
                (others if is_schema else values).add(str(link))
        return sorted(values), sorted(others - values)

    def set_graph_linked_namespaces(self, graph):
        values, others = self.getAllURIS(graph)
        self.setLinkedNamespaces(values)
        self.setLinkedNamespaces(others, as_value=False)

    def set_namespaces(self, graph):
        namespaces = {}
        known_namespace_regex = [
            r"https?:\/\/vocab\.nerc\.ac\.uk\/collection\/[A-Z][0-9]+\/current\/",
            r"https?:\/\/purl\.obolibrary\.org\/obo\/[a-z]+(\.owl|#)",
        ]
        try:
            nm = graph.namespace_manager
            possible = set(graph.predicates()).union(graph.objects(None, RDF.type))
            alluris = set(graph.objects()).union(set(graph.subjects()))
            # namespaces from mentioned objects and subjects uris (best try)
            for uri in alluris:
                uri = str(uri)
                if is_url(uri):
                    for known_pattern in known_namespace_regex:
                        kpm = re.match(known_pattern, uri)
                        if kpm:
                            uri = kpm[0]
                            self.namespaces.append(str(uri))
                        else:
                            uri = str(uri).strip().rstrip("/#")
                            if "#" in uri:
                                namespace_candidate = uri.rsplit("#", 1)[0]
                            else:
                                namespace_candidate = uri.rsplit("/", 1)[0]
                            if namespace_candidate != uri:
                                self.namespaces.append(namespace_candidate)
                            else:
                                namespace_candidate = uri.rsplit("#", 1)[0]
                                if namespace_candidate != uri:
                                    self.namespaces.append(namespace_candidate)
            # defined namespaces
            namespacedict = {}
            sortedns = {}
            for predicate in possible:
                # Skip non-URI terms (e.g., unmapped JSON-LD keys like "codeListValue")
                if not is_url(str(predicate)):
                    continue
                try:
                    prefix, namespace, _local = nm.compute_qname(predicate)
                    if namespace in namespacedict:
                        namespacedict[str(namespace)] += 1
                    else:
                        namespacedict[str(namespace)] = 1
                    namespaces[prefix] = namespace
                except ValueError:
                    self.logger.debug(f"Could not split URI for predicate: {predicate}")
                    continue
            sortedns = sorted(namespacedict, key=lambda x: namespacedict[x], reverse=True)
            if sortedns:
                self.namespaces.extend(sortedns)
            self.namespaces = list(set(self.namespaces))
        except Exception as e:
            traceback.print_exc()

            self.logger.info(f"FsF-F2-01M : RDF Namespace detection error -: {e}")
        return namespaces

    def get_metadata_from_graph(self, rdf_response_graph):
        rdf_metadata = {}
        if rdf_response_graph:
            ontology_indicator = [
                rdflib.term.URIRef("http://www.w3.org/2004/02/skos/core#"),
                rdflib.term.URIRef("http://www.w3.org/2002/07/owl#"),
            ]
            if isinstance(rdf_response_graph, (rdflib.graph.Graph, rdflib.graph.ConjunctiveGraph)):
                self.logger.info("FsF-F2-01M : Found RDF Graph which was sucessfully parsed")
                self.logger.info("FsF-F2-01M : Trying to identify namespaces in RDF Graph")
                graph_namespaces = self.set_namespaces(rdf_response_graph)
                schema_metadata, dcat_metadata, skos_metadata = {}, {}, {}
                if rdflib.term.URIRef("http://www.w3.org/ns/dcat#") in graph_namespaces.values():
                    self.logger.info("FsF-F2-01M : RDF Graph seems to contain DCAT metadata elements")
                    dcat_metadata = self.get_dcat_metadata(rdf_response_graph)
                if (
                    rdflib.term.URIRef("http://schema.org/") in graph_namespaces.values()
                    or rdflib.term.URIRef("https://schema.org/") in graph_namespaces.values()
                ):
                    self.logger.info("FsF-F2-01M : RDF Graph seems to contain schema.org metadata elements")
                    schema_metadata = self.get_schemaorg_metadata(rdf_response_graph)
                if bool(set(ontology_indicator) & set(graph_namespaces.values())):
                    self.logger.info("FsF-F2-01M : RDF Graph seems to contain SKOS/OWL metadata elements")
                    skos_metadata = self.get_ontology_metadata(rdf_response_graph)
                # merging metadata dicts
                try:
                    rdf_metadata = (
                        self.exclude_null(skos_metadata)
                        | self.exclude_null(dcat_metadata)
                        | self.exclude_null(schema_metadata)
                    )
                except Exception as e:
                    self.logger.warning(f"FsF-F2-01M : Could not merge RDF metadata -: {e}")
                if not rdf_metadata:
                    self.logger.info(
                        "FsF-F2-01M : Could not find DCAT, schema.org or SKOS/OWL metadata, continuing with generic SPARQL"
                    )
                    rdf_metadata = self.get_sparqled_metadata(rdf_response_graph)
                self.set_rdf_standard_evidence(rdf_response_graph, graph_namespaces)
            else:
                self.logger.info(f"FsF-F2-01M : Expected RDF Graph but received -: {self.content_type}")
        return rdf_metadata

    async def parse_metadata(self):
        """Parse the metadata given RDF graph.

        Returns
        ------
        str
            a string of source name
        dict
            a dictionary of metadata in RDF graph
        """
        rdf_metadata = dict()
        rdf_response_graph = None
        # if self.rdf_graph is None:
        content_type = None
        rdf_response = None
        if not self.json_ld_content and self.target_url:
            if self.preloaded_response is not None:
                # retrieved already (successful response), see __init__
                response = self.response = self.preloaded_response
                self.add_standard_evidence(self.content_type_profiles(response.headers), EVIDENCE_DECLARED)
            else:
                # only successful responses are returned - error pages (404 HTML etc.) are no RDF metadata
                response = await self.request(self.target_url, accept=self.accept_type or AcceptTypes.rdf)
            if response is not None:
                self.resolved_url = response.redirect_url or self.target_url
                # declared type, or the detected one if the declared type is generic or wrong (see there)
                content_type = self.parsing_content_type()
                rdf_response = response.content  # as retrieved, parsed below
        else:
            self.content_type = "application/ld+json"
            content_type = self.content_type
            rdf_response = self.json_ld_content
        if content_type is not None:
            content_type = content_type.split(";", 1)[0].strip().lower()
            # handle JSON-LD
            json_types = [
                "application/ld+json",
                "application/json",
                "application/vnd.schemaorg.ld+json",
                "application/x-ro-crate+json",  # identified by s-uji (custom signatures)
            ]
            # the preferred type (e.g. the type attribute of a typed link) only decides if the response itself
            # tells nothing (text/plain, octet-stream, none); formerly it also overruled e.g. Turtle
            pref_mime_type = normalize_content_type(self.pref_mime_type)
            if content_type in json_types or (pref_mime_type in json_types and content_type in TYPES_WITHOUT_FAMILY):
                if self.target_url:
                    jsonld_source_url = self.resolved_url
                else:
                    jsonld_source_url = "landing page"
                if self.json_ld_content:
                    self.source_name = MetadataSources.SCHEMAORG_EMBEDDED
                    self.metadata_format = MetadataFormats.JSONLD
                else:
                    self.metadata_format = MetadataFormats.JSONLD
                    if (
                        self.source_name != MetadataSources.RDF_TYPED_LINKS
                        and self.source_name != MetadataSources.RDF_SIGNPOSTING_LINKS
                    ):
                        self.source_name = MetadataSources.SCHEMAORG_NEGOTIATED
                if rdf_response:
                    self.logger.info("FsF-F2-01M : Try to parse RDF (JSON-LD) from -: %s" % (jsonld_source_url))
                    if isinstance(rdf_response, bytes):
                        try:
                            rdf_response = rdf_response.decode("utf-8")
                        except:
                            pass
                    if isinstance(rdf_response, dict) or isinstance(rdf_response, list):
                        self.logger.info(
                            "FsF-F2-01M : Try to parse JSON-LD retrieved as dict or list like structure from -: %s"
                            % (jsonld_source_url)
                        )
                        # JSON string from  dict delivered by extruct
                        try:
                            rdf_response = json.dumps(rdf_response)
                        except Exception as e:
                            self.logger.warning(f"FsF-F2-01M : Could not serialise JSON-LD structure -: {e}")
                    # try to make graph from JSON-LD string
                    if isinstance(rdf_response, str) and rdf_response not in ["null", "None"]:
                        # url escape malformed (spaces) URIs
                        try:
                            suris = re.findall(r'"http[s]?:\/\/(.*?)"', rdf_response)
                            for suri in suris:
                                if " " in suri:
                                    rsuri = urllib.parse.quote(suri)
                                    rdf_response = rdf_response.replace(suri, rsuri)
                        except:
                            pass
                        # encoding
                        try:
                            rdf_response = str(rdf_response).encode("utf-8")
                        except:
                            self.logger.info("FsF-F2-01M : UTF-8 string conversion of JSON-LD failed")
                            pass
                        self.logger.info(
                            "FsF-F2-01M : Try to parse JSON-LD using RDFLib retrieved as string from -: %s"
                            % (jsonld_source_url)
                        )
                        try:
                            # pre-check for valid json
                            json_valid = False
                            try:
                                json_ = json.loads(rdf_response)
                                if isinstance(json_, dict):
                                    # add @context URIs to namespaces which are otherwise lost
                                    if isinstance(json_.get("@context"), list):
                                        for j_ctx in json_.get("@context"):
                                            if isinstance(j_ctx, str):
                                                self.namespaces.append(str(j_ctx))
                                            elif isinstance(j_ctx, dict):
                                                self.namespaces.extend(j_ctx.values())
                                    elif isinstance(json_.get("@context"), str):
                                        self.namespaces.append(str(json_.get("@context")))
                                    self.set_jsonld_context_evidence(json_.get("@context"))
                                    # pre check for invalid reverse
                                    if isinstance(json_.get("@reverse"), list):
                                        json_valid = False
                                        self.logger.warning("FsF-F2-01M : JSON-LD contains invalid @reverse properties")
                                json_valid = True
                            except Exception:
                                self.logger.warning("FsF-F2-01M : Given JSON-LD seems to be invalid JSON")
                            if json_valid:
                                jsonldgraph = rdflib.ConjunctiveGraph(identifier=self.resolved_url)
                                warning_timer = threading.Timer(
                                    5.0,
                                    lambda: self.logger.warning(
                                        "FsF-F2-01M : JSON-LD parsing is taking longer than 5 seconds, "
                                        "the remote @context may be slow to load -: %s",
                                        self.resolved_url,
                                    ),
                                )
                                warning_timer.start()
                                try:
                                    rdf_response_graph = jsonldgraph.parse(
                                        data=rdf_response, format="json-ld", publicID=self.resolved_url
                                    )
                                finally:
                                    warning_timer.cancel()

                                self.set_graph_linked_namespaces(jsonldgraph)

                        except Exception as e:
                            self.logger.info(f"FsF-F2-01M : Parsing error (RDFLib), failed to extract JSON-LD -: {e}")
            # AcceptTypes.list() is a staticmethod returning the mime types of ALL accept types (incl. text/html),
            # therefore the RDF mime types are taken from the enum values. RDF/XML delivered with a generic
            # XML content type (application/xml, text/xml) is recognised by its root element.
            elif content_type in [
                *_mime_types(AcceptTypes.rdf, AcceptTypes.rdfxml, AcceptTypes.nt),
                "text/plain",
            ] or _is_rdf_xml(content_type, rdf_response):
                self.metadata_format = MetadataFormats.RDF
                # parse all other RDF formats (non JSON-LD schema.org)
                format_dict = {
                    "text/ttl": "turtle",
                    "application/xhtml+xml": "rdfa",
                    "application/n-triples": "nt",
                    "application/n-quads": "nquads",
                }

                if content_type in format_dict:
                    parseformat = (None, format_dict[content_type])
                else:
                    parseformat = re.search(r"[\/+]([a-z0-9]+)$", str(content_type))
                if parseformat:
                    parse_format = str(parseformat[1])
                    if parse_format == "rdfa":
                        self.metadata_format = MetadataFormats.RDFA
                    if parse_format not in [
                        "xml",
                        "n3",
                        "turtle",
                        "nt",
                        "pretty-xml",
                        "trix",
                        "trig",
                        "nquads",
                        "json-ld",
                        "hext",
                    ]:
                        parse_format = "turtle"  # default
                    RDFparsed = False
                    self.logger.info(f"FsF-F2-01M : Try to parse RDF from -: {self.target_url} as {parse_format}")
                    badline = None
                    while not RDFparsed:
                        try:
                            graph = rdflib.Graph(identifier=self.resolved_url)
                            graph.parse(data=rdf_response, format=parse_format)
                            rdf_response_graph = graph
                            self.set_graph_linked_namespaces(rdf_response_graph)
                            RDFparsed = True
                        except Exception as e:
                            # <unknown>:74964:92: unclosed token
                            errorlinematch = re.search(r"\sline\s([0-9]+)", str(e))
                            if not errorlinematch:
                                errorlinematch = re.search(r"<unknown>:([0-9]+)", str(e))
                            if errorlinematch and parseformat[1] != "xml":
                                if int(errorlinematch[1]) + 1 != badline:
                                    badline = int(errorlinematch[1])
                                    self.logger.warning(
                                        "FsF-F2-01M : Failed to parse RDF, trying to fix RDF string and retry parsing everything before line -: %s "
                                        % str(badline)
                                    )
                                    if isinstance(rdf_response, str):
                                        rdf_response = rdf_response.encode("utf-8")
                                    splitRDF = rdf_response.splitlines()
                                    if len(splitRDF) >= 1 and badline <= len(splitRDF) and badline > 1:
                                        rdf_response = b"\n".join(splitRDF[: badline - 1])
                                    else:
                                        RDFparsed = True  # end reached
                                else:
                                    RDFparsed = True
                            else:
                                RDFparsed = True  # give up
                            if not RDFparsed:
                                continue
                            else:
                                self.logger.warning(f"FsF-F2-01M : Failed to parse RDF -: {self.target_url} {e!s}")

                else:
                    self.logger.info(
                        f"FsF-F2-01M : Could not determine RDF serialisation format for -: {self.target_url}"
                    )
            else:
                self.logger.info(
                    "FsF-F2-01M : Seems not to be a RDF serialisation F-UJI asked for, therefore skipped parsing RDF from -: %s, %s"
                    % (self.target_url, content_type)
                )

        if rdf_response_graph is not None:
            await self.retrieve_remote_dcat_distributions(rdf_response_graph)

        if not rdf_metadata:
            rdf_metadata = self.get_metadata_from_graph(rdf_response_graph)

        return self.source_name, rdf_metadata

    async def retrieve_remote_dcat_distributions(self, graph):
        """Retrieve DCAT distributions which are only referenced by URI (no accessURL, downloadURL
        or accessService in the graph) via RequestHelper. Results are stored in
        self.remote_dcat_distributions and used by get_dcat_metadata()."""
        try:
            candidates = []
            for dist in graph.objects(None, DCAT_NS.distribution):
                if not isinstance(dist, rdflib.term.URIRef) or not is_url(str(dist)):
                    continue
                if (
                    graph.value(dist, DCAT_NS.accessURL)
                    or graph.value(dist, DCAT_NS.downloadURL)
                    or graph.value(dist, DCAT_NS.accessService)
                ):
                    continue
                if str(dist) not in self.remote_dcat_distributions and str(dist) not in candidates:
                    candidates.append(str(dist))
        except Exception as e:
            self.logger.info(f"FsF-F2-01M : Could not identify remote DCAT distributions -: {e}")
            return
        if not candidates:
            return
        if len(candidates) > MAX_REMOTE_DCAT_DISTRIBUTIONS:
            self.logger.info(
                f"FsF-F2-01M : Found {len(candidates)} remote DCAT distributions, "
                f"retrieving the first {MAX_REMOTE_DCAT_DISTRIBUTIONS} only"
            )
            candidates = candidates[:MAX_REMOTE_DCAT_DISTRIBUTIONS]
        results = await asyncio.gather(*(self._retrieve_dcat_distribution(u) for u in candidates))
        self.remote_dcat_distributions.update(zip(candidates, results, strict=True))

    async def _retrieve_dcat_distribution(self, disturl):
        self.logger.info(f"FsF-F2-01M : Trying to retrieve DCAT distribution from remote location -: {disturl}")
        try:
            request_helper = RequestHelper(disturl, self.logger)
            request_helper.setAcceptType(AcceptTypes.rdf)
            request_helper.setAuthToken(self.auth_token, self.auth_token_type)
            await request_helper.content_negotiate("FsF-F2-01M")
            response = request_helper.response
            if response.status != 200 or not response.content:
                self.logger.info(
                    f"FsF-F2-01M : Failed to retrieve DCAT distribution -: {disturl}, status -: {response.status}"
                )
                return None
            distgraph = rdflib.Graph()
            distgraph.parse(data=response.content, format=_rdflib_format(response.content_type), publicID=disturl)
            return distgraph
        except Exception as e:
            self.logger.info(f"FsF-F2-01M : Failed to parse DCAT distribution -: {disturl} -: {e}")
            return None

    def get_sparqled_metadata(self, g):
        """Get the default metadata given the RDF graph.

        Parameters
        ----------
        g : RDF.ConjunctiveGraph
            RDF Conjunctive Graph object

        Returns
        ------
        dict
            a dictionary of metadata in RDF graph
        """
        meta = dict()

        try:
            if len(g) >= 1:
                self.logger.info("FsF-F2-01M : Trying to query generic SPARQL on RDF, found triples: -:" + str(len(g)))
                r = g.query(Mapper.GENERIC_SPARQL.value)
                # the OPTIONAL patterns return one row per combination of values: collect all rows of the
                # first described resource, keep all values of repeatable properties, the first value otherwise
                multi_valued = ["keywords", "creator"]
                selected_dataset = None
                for row in r:
                    row_dict = row.asdict()
                    row_dataset = row_dict.pop("dataset", None)
                    if selected_dataset is None:
                        if not any(
                            v is not None and not isinstance(v, rdflib.term.BNode) and k != "object_type"
                            for k, v in row_dict.items()
                        ):
                            continue
                        selected_dataset = row_dataset
                    elif row_dataset != selected_dataset:
                        continue
                    for row_property, row_value in row_dict.items():
                        if row_property is not None:
                            if row_property in [
                                "references",
                                "source",
                                "isVersionOf",
                                "isReferencedBy",
                                "isPartOf",
                                "hasVersion",
                                "replaces",
                                "hasPart",
                                "citation",
                                "isReplacedBy",
                                "requires",
                                "isRequiredBy",
                            ]:
                                if row_value is None:
                                    continue
                                if not meta.get("related_resources"):
                                    meta["related_resources"] = []
                                rel = {"related_resource": str(row_value), "relation_type": row_property}
                                if rel not in meta["related_resources"]:
                                    meta["related_resources"].append(rel)
                            elif row_value and not isinstance(row_value, rdflib.term.BNode):
                                if row_property in multi_valued:
                                    meta.setdefault(row_property, [])
                                    if str(row_value) not in meta[row_property]:
                                        meta[row_property].append(str(row_value))
                                elif row_property not in meta:
                                    meta[row_property] = str(row_value)
            else:
                self.logger.warning(
                    "FsF-F2-01M : Graph seems to contain no triple, skipping core metadata element test"
                )
        except Exception as e:
            self.logger.info(f"FsF-F2-01M : SPARQLing error -: {e}")
        if len(meta) <= 0:
            goodtriples = []
            has_xhtml = False
            for t in list(g):
                # exclude xhtml properties/predicates:
                if "/xhtml/vocab" not in t[1] and "/ogp.me" not in t[1]:
                    goodtriples.append(t)
                else:
                    has_xhtml = True
            if has_xhtml:
                self.logger.info(
                    "FsF-F2-01M : Found RDFa like triples but at least some of them seem to be XHTML or OpenGraph properties which are excluded"
                )
            if len(goodtriples) > 1:
                if not meta.get("object_type"):
                    meta["object_type"] = "Other"
                self.logger.info(
                    "FsF-F2-01M : Could not find core metadata elements through generic SPARQL query on RDF but found "
                    + str(len(goodtriples))
                    + " triples in the given graph"
                )
        elif meta.get("object_type"):
            # Ignore non CreativeWork schema.org types' metadata
            if "schema.org" in meta["object_type"]:
                if meta["object_type"].split("/")[-1].lower() not in self.SCHEMA_ORG_CREATIVEWORKS:
                    self.logger.info(
                        "FsF-F2-01M : Ignoring SPARQLed metadata: seems to be non CreativeWork schema.org type: "
                        + str(meta["object_type"])
                    )
                    # ignore all metadata but keep the type
                    meta = {"object_type": meta["object_type"]}
            if meta:
                self.logger.info(
                    "FsF-F2-01M : Found some core metadata elements through generic SPARQL query on RDF -: "
                    + str(meta.keys())
                )
        return meta

    def get_core_metadata(self, g, item, type="Dataset"):
        """Get the core (domain agnostic, DCAT, DC, schema.org) metadata given in RDF graph.

        Parameters
        ----------
        g : RDF.ConjunctiveGraph
            RDF Conjunctive Graph object
        item : Any
            item to be found the metadata
        type : str
            type of object

        Returns
        ------
        dict
            a dictionary of core metadata in RDF graph
        """
        DCAT = Namespace("http://www.w3.org/ns/dcat#")
        SMA = Namespace("http://schema.org/")
        ODLR = Namespace("http://www.w3.org/ns/odrl/2/")
        meta = dict()
        # default sparql
        self.logger.info(
            "FsF-F2-01M : Trying to get some core domain agnostic (DCAT, DC, schema.org) metadata from RDF graph"
        )
        if not meta.get("object_identifier"):
            meta["object_identifier"] = []
            for identifier in (
                list(g.objects(item, DC.identifier))
                + list(g.objects(item, DCTERMS.identifier))
                + list(g.objects(item, SDO.identifier))
                + list(g.objects(item, SMA.identifier))
                + list(g.objects(item, SDO.sameAs))
                + list(g.objects(item, SMA.sameAs))
                + list(g.objects(item, SMA.url))
                + list(g.objects(item, SDO.url))
            ):
                idvalue = g.value(identifier, SDO.value) or g.value(identifier, SMA.value)
                if idvalue:
                    identifier = idvalue
                meta["object_identifier"].append(str(identifier))
        if not meta.get("language"):
            meta["language"] = str(
                g.value(item, DC.language)
                or g.value(item, DCTERMS.language)
                or g.value(item, SDO.inLanguage)
                or g.value(item, SMA.inLanguage)
            )
        if not meta.get("title"):
            meta["title"] = str(
                g.value(item, DC.title)
                or g.value(item, DCTERMS.title)
                or g.value(item, SMA.name)
                or g.value(item, SDO.name)
                or g.value(item, SMA.headline)
                or g.value(item, SDO.headline)
            )
        if not meta.get("summary"):
            meta["summary"] = str(
                g.value(item, DC.description)
                or g.value(item, DCTERMS.description)
                or g.value(item, DCTERMS.abstract)
                or g.value(item, SMA.description)
                or g.value(item, SDO.description)
                or g.value(item, SMA.abstract)
                or g.value(item, SDO.abstract)
            )
        if not meta.get("publication_date"):
            meta["publication_date"] = str(
                g.value(item, DC.date)
                or g.value(item, DCTERMS.date)
                or g.value(item, DCTERMS.issued)
                or g.value(item, SMA.datePublished)
                or g.value(item, SMA.dateCreated)
                or g.value(item, SDO.datePublished)
                or g.value(item, SDO.dateCreated)
            )
        if not meta.get("publisher"):
            meta["publisher"] = []
            for publisher in (
                list(g.objects(item, DC.publisher))
                or list(g.objects(item, DCTERMS.publisher))
                or list(g.objects(item, SMA.publisher))
                or list(g.objects(item, SDO.publisher))
                or list(g.objects(item, SMA.provider))
                or list(g.objects(item, SDO.provider))
            ):
                publishername = (
                    g.value(publisher, FOAF.name) or (g.value(publisher, SMA.name)) or (g.value(publisher, SDO.name))
                )
                publisheruri = (
                    g.value(publisher, FOAF.homepage) or (g.value(publisher, SMA.url)) or (g.value(publisher, SDO.url))
                )
                publisheridentifiers = (
                    list(g.objects(publisher, FOAF.homepage))
                    or list(g.objects(publisher, SMA.identifier))
                    or list(g.objects(publisher, SDO.identifier))
                )
                publishersameas = list(g.objects(publisher, SMA.sameAs)) or list(g.objects(publisher, SDO.sameAs))
                publisherids = []
                pubidh = IdentifierHelper(str(publisher))
                if pubidh.preferred_schema:
                    publisherids.append(str(publisher))

                for pid in publisheridentifiers:
                    if pid is None:
                        continue
                    val = g.value(pid, SDO.value) or g.value(pid, SMA.value)
                    if val:
                        publisherids.append(str(val))
                    else:
                        publisherids.append(str(pid))

                for psameas in publishersameas:
                    publisherids.append(str(psameas))

                if publisheruri or publishername:
                    meta["publisher"].append({"name": publishername, "url": publisheruri, "id": publisherids})

                if not meta.get("publisher"):
                    meta["publisher"].append(str(publisher))
            # meta['publisher'] = str(g.value(item, DC.publisher) or g.value(item, DCTERMS.publisher) or
            #                     g.value(item, SMA.publisher) or g.value(item, SDO.publisher) or g.value(item, SMA.provider) or g.value(item, SDO.provider))
        if not meta.get("keywords"):
            meta["keywords"] = []
            for keyword in (
                list(g.objects(item, DCAT.keyword))
                + list(g.objects(item, DCTERMS.subject))
                + list(g.objects(item, DC.subject))
                + list(g.objects(item, SMA.keywords))
                + list(g.objects(item, SDO.keywords))
            ):
                meta["keywords"].append(str(keyword))
        # TODO creators, contributors
        if not meta.get("creator"):
            meta["creator"] = []
            for creator in (
                list(g.objects(item, DCTERMS.creator))
                + list(g.objects(item, DC.creator))
                + list(g.objects(item, SMA.creator))
                + list(g.objects(item, SDO.creator))
                + list(g.objects(item, SMA.author))
                + list(g.objects(item, SDO.author))
            ):
                if g.value(creator, FOAF.name):
                    meta["creator"].append(str(g.value(creator, FOAF.name)))
                elif g.value(creator, SMA.name):
                    meta["creator"].append(str(g.value(creator, SMA.name)))
                else:
                    meta["creator"].append(str(creator))

        if not meta.get("contributor"):
            meta["contributor"] = []
            for contributor in (
                list(g.objects(item, DCTERMS.contributor))
                + list(g.objects(item, DC.contributor))
                + list(g.objects(item, SMA.contributor))
                + list(g.objects(item, SDO.contributor))
            ):
                meta["contributor"].append(str(contributor))

        if not meta.get("license"):
            license_item = g.value(item, DCTERMS.license) or g.value(item, SDO.license) or g.value(item, SMA.license)
            # schema.org
            license_value = str(license_item)
            if g.value(license_item, SDO.url) or g.value(license_item, SMA.url):
                license_value = g.value(license_item, SDO.url) or g.value(license_item, SMA.url)
            meta["license"] = str(license_value)
        if not meta.get("access_level"):
            meta["access_level"] = str(
                g.value(item, DCTERMS.accessRights)
                or g.value(item, DCTERMS.rights)
                or g.value(item, DC.rights)
                or g.value(item, ODLR.hasPolicy)
                or g.value(item, SDO.conditionsOfAccess)
                or g.value(item, SMA.conditionsOfAccess)
            )
        if not meta.get("related_resources"):
            meta["related_resources"] = []
            for dctrelationtype in [
                DCTERMS.references,
                DCTERMS.source,
                DCTERMS.isVersionOf,
                DCTERMS.isReferencedBy,
                DCTERMS.isPartOf,
                DCTERMS.hasVersion,
                DCTERMS.replaces,
                DCTERMS.hasPart,
                DCTERMS.isReplacedBy,
                DCTERMS.requires,
                DCTERMS.isRequiredBy,
            ]:
                for dctrelation in g.objects(item, dctrelationtype):
                    target = self._related_resource_target(g, dctrelation)
                    if target:
                        meta["related_resources"].append(
                            {"related_resource": target, "relation_type": str(dctrelationtype)}
                        )
            for schemarelationtype in [
                SMA.isPartOf,
                SMA.includedInDataCatalog,
                SMA.subjectOf,
                SMA.isBasedOn,
                SMA.sameAs,
                SMA.citation,
                SDO.isPartOf,
                SDO.includedInDataCatalog,
                SDO.subjectOf,
                SDO.isBasedOn,
                SDO.sameAs,
                SDO.citation,
            ]:
                for schemarelation in g.objects(item, schemarelationtype):
                    target = self._related_resource_target(g, schemarelation)
                    if target:
                        meta["related_resources"].append(
                            {"related_resource": target, "relation_type": str(schemarelationtype)}
                        )

        if meta:
            meta["object_type"] = type
            meta = {k: v for k, v in meta.items() if v not in [None, "None", []]}
            self.logger.info(
                "FsF-F2-01M : Found some core domain agnostic (DCAT, DC, schema.org) metadata from RDF graph -: "
                + str(meta)
            )
        return meta

    @staticmethod
    def _related_resource_target(g, node):
        """Value reported for a related resource: the URI or literal; for a blank node (e.g. a schema.org object
        without @id) its url, identifier or sameAs if given, otherwise the blank node itself (as in F-UJI 4.0.1).
        Every typed relation with a value counts (FsF-I3-01M), whatever the value is."""
        if not isinstance(node, rdflib.term.BNode):
            return str(node)
        SMA = Namespace("http://schema.org/")
        for prop in (SDO.url, SMA.url, SDO.identifier, SMA.identifier, SDO.sameAs, SMA.sameAs, DCTERMS.identifier):
            value = g.value(node, prop)
            if value is not None and not isinstance(value, rdflib.term.BNode):
                return str(value)
        return str(node)

    def get_ontology_metadata(self, graph):
        """Get the ontology given RDF graph.

        Parameters
        ----------
        graph : RDF.ConjunctiveGraph
            RDF Conjunctive Graph object

        Returns
        ------
        dict
            a dictionary of Ontology in RDF graph
        """
        ont_metadata = dict()
        # the type of the vocabulary itself is the resource type (ontology, conceptscheme, collection are
        # valid resource types), first match wins
        for ontology_type, label in (
            (OWL_NS.Ontology, "OWL Ontology"),
            (SKOS.ConceptScheme, "SKOS Ontology"),
            (SKOS.Collection, "SKOS Ontology"),
        ):
            ontologies = list(graph[: RDF.type : ontology_type])
            if ontologies:
                self.logger.info(f"FsF-F2-01M : RDF Graph seems to represent a {label} -: {ontology_type}")
                return self.get_core_metadata(graph, ontologies[0], type=str(ontology_type))
        self.logger.info("FsF-F2-01M : Could not parse Ontology RDF")
        return ont_metadata

    def set_jsonld_context_evidence(self, context):
        """Context URLs (strings) and @vocab determine the document; prefix mappings are vocabularies used in it."""
        for ctx in context if isinstance(context, list) else [context]:
            if isinstance(ctx, str):
                self.jsonld_context_root.append(ctx)
            elif isinstance(ctx, dict):
                for key, value in ctx.items():
                    if key == "@vocab" and isinstance(value, str):
                        self.jsonld_context_root.append(value)
                    elif isinstance(value, str) and not key.startswith("@") and is_url(value):
                        self.jsonld_context_terms.append(value)

    @staticmethod
    def _namespace_of(uri):
        uri = str(uri)
        if "#" in uri:
            return uri.rsplit("#", 1)[0] + "#"
        return uri.rsplit("/", 1)[0] + "/"

    def set_rdf_standard_evidence(self, graph, graph_namespaces):
        """declared: conformsTo of the main entity and of nodes about it (e.g. the RO-Crate metadata descriptor);
        root: JSON-LD context URLs and @vocab, namespaces of the main entity's types (all types if there is
        no main entity); for a main entity without type the namespaces of its own properties, for an ontology or
        SKOS vocabulary as main entity both, as OWL / SKOS are no metadata standards and the vocabulary metadata are given with other
        vocabularies (Dublin Core, VANN, MOD ...); secondary: namespaces of predicates and types used in the
        graph, JSON-LD prefixes. Namespaces of values (licenses, ORCIDs ...) are no evidence."""
        try:
            main_item, _types, type_uris = self.get_main_entity(graph)
            declared = []
            property_uris = []
            if main_item is not None:
                main_types = sorted(str(t) for t in set(graph.objects(main_item, RDF.type)))
                is_ontology = bool(ONTOLOGY_TYPES.intersection(graph.objects(main_item, RDF.type)))
                if is_ontology or not main_types:
                    property_uris = [p for p in set(graph.predicates(main_item, None)) if p != RDF.type]
                self.logger.info(
                    f"FsF-R1.3-01M : Main entity of RDF graph -: {main_item} (type: {main_types}"
                    + (f", {'ontology' if is_ontology else 'no type'}" if property_uris else "")
                    + (": namespaces of its properties count as used standards)" if property_uris else ")")
                )
                describing = {main_item}
                for about in (SDO.about, SCHEMA_HTTP.about):
                    describing.update(graph.subjects(about, main_item))
                for node in describing:
                    for conforms in (DCTERMS.conformsTo, SCHEMA_CONFORMS_TO, SCHEMA_HTTP.conformsTo):
                        for value in graph.objects(node, conforms):
                            if isinstance(value, rdflib.term.URIRef) or is_url(str(value)):
                                declared.append(str(value))
                            else:
                                # conformsTo given as node, e.g. {"@id": ...} with a URL as schema:url
                                declared.extend(str(u) for u in graph.objects(value, SDO.url))
            else:
                type_uris = list(graph.objects(None, RDF.type))
                self.logger.info(
                    "FsF-R1.3-01M : No main entity in RDF graph, the namespaces of all types count as used standards"
                )
            self.add_standard_evidence(declared, EVIDENCE_DECLARED)
            self.add_standard_evidence(self.jsonld_context_root, EVIDENCE_ROOT)
            self.add_standard_evidence([self._namespace_of(t) for t in type_uris or []], EVIDENCE_ROOT)
            self.add_standard_evidence(sorted({self._namespace_of(p) for p in property_uris}), EVIDENCE_ROOT)
            self.add_standard_evidence([str(ns) for ns in (graph_namespaces or {}).values()], EVIDENCE_SECONDARY)
            self.add_standard_evidence(self.jsonld_context_terms, EVIDENCE_SECONDARY)
        except Exception as e:
            self.logger.info(f"FsF-R1.3-01M : Could not determine metadata standard evidence in RDF -: {e}")

    def get_main_entity(self, graph):
        cached_graph, cached = self._main_entity_cache
        if cached_graph is graph and cached is not None:
            return cached
        result = self._get_main_entity(graph)
        self._main_entity_cache = (graph, result)
        return result

    # DOI given as input of the assessment (normalised), set by the harvester
    input_doi = None

    @staticmethod
    def normalized_doi(identifier):
        """DOI in lower case without resolver or prefix, None if the identifier is no DOI
        (a landing page URL which contains a DOI is none)"""
        match = re.match(
            r"(?:https?://(?:dx\.|www\.)?doi\.org/|info:doi/|doi:\s*)?(10\.\d{4,9}/\S+)$",
            urllib.parse.unquote(str(identifier or "").strip()),
            re.IGNORECASE,
        )
        return match[1].lower() if match else None

    def _input_doi_entity(self, graph):
        """The described entity (it has a title or name) whose IRI is the DOI given as input, or None"""
        if not self.input_doi:
            return None
        titles = (DCTERMS.title, DC.title, SDO.name, SCHEMA_HTTP.name, SDO.headline, SCHEMA_HTTP.headline, RDFS.label)
        items = {
            s for s in graph.subjects() if isinstance(s, rdflib.URIRef) and self.normalized_doi(s) == self.input_doi
        }
        items = [i for i in items if any((i, title, None) in graph for title in titles)]
        # several spellings of the DOI: the one with most statements
        return max(items, key=lambda i: (len(list(graph.predicate_objects(i))), str(i)), default=None)

    @staticmethod
    def _untyped_root_entities(graph):
        """Entities without rdf:type which refer to typed ones (e.g. to their authors) but are not referred to
        themselves, as candidates for the main entity. A document which is only about a typed entity is none.
        No candidates if a typed entity is not referred to, i.e. may be the main entity itself."""
        typed = set(graph.subjects(RDF.type, None))
        if any(not set(graph.subjects(None, item)) - {item} for item in typed):
            return []
        about = {FOAF.primaryTopic, FOAF.topic, SDO.about, SCHEMA_HTTP.about, SDO.mainEntity, SCHEMA_HTTP.mainEntity}
        entities = []
        for item in set(graph.subjects()) - typed:
            references = {p for p, o in graph.predicate_objects(item) if o in typed}
            if references and not references & about and not set(graph.subjects(None, item)) - {item}:
                entities.append(
                    {
                        "item": item,
                        "nosbj": 0,
                        "noprp": len(list(graph.objects(subject=item))),
                        "types": [],
                        "ns": [],
                        "score": 0,
                        "creative_work": False,
                    }
                )
        return sorted(entities, key=lambda entity: str(entity["item"]))

    def _get_main_entity(self, graph):
        main_entity_item, main_entity_type, main_entity_namespace = None, None, None
        # Finding the main entity of the graph
        graph_entity_list = []
        main_entity = {}
        self.main_entity_is_creative_work = False
        creative_work_detected = False
        # we aim to only test creative works and subtypes taking the terms (names) from schema.org
        creative_work_types = Preprocessor.get_schema_org_creativeworks()
        try:
            input_entity = self._input_doi_entity(graph)
            if input_entity is not None:
                type_uris = list(dict.fromkeys(graph.objects(input_entity, RDF.type)))
                type_names = [re.split(r"/|#", str(tp))[-1] for tp in type_uris]
                self.main_entity_is_creative_work = any(
                    tp in ONTOLOGY_TYPES or name.lower() in creative_work_types
                    for tp, name in zip(type_uris, type_names, strict=True)
                )
                self.logger.info(
                    f"FsF-F2-01M : Main entity in RDF is the DOI to be assessed -: {input_entity} (type: {type_names})"
                )
                return input_entity, type_names, type_uris
            for cw in list(graph.subjects(predicate=RDF.type)):
                types = list(graph.objects(predicate=RDF.type, subject=cw))
                types_names = []
                namespaces = []
                is_creative_work = False
                for tp in types:
                    type_name = re.split(r"/|#", str(tp))[-1]
                    # ontologies and SKOS vocabularies by their full type URI, other types by their name
                    if tp in ONTOLOGY_TYPES or type_name.lower() in creative_work_types:
                        creative_work_detected = True
                        is_creative_work = True
                    types_names.append(type_name)
                    namespaces.append(tp)
                nsbj = len(list(graph.subjects(object=cw)))
                nprp = len(list(graph.objects(subject=cw)))
                graph_entity_list.append(
                    {
                        "item": cw,
                        "nosbj": nsbj,
                        "noprp": nprp,
                        "types": types_names,
                        "ns": namespaces,
                        "score": 0,
                        "creative_work": is_creative_work,
                    }
                )
            # core metadata is only taken from creative works (and subtypes): if there are any, only they compete
            if creative_work_detected:
                graph_entity_list = [gel for gel in graph_entity_list if gel["creative_work"]]
            else:
                # e.g. Crossref: the article has no type, only its authors (foaf:Person) have one
                graph_entity_list = self._untyped_root_entities(graph) or graph_entity_list
            # score
            if graph_entity_list:
                max_prp = max(graph_entity_list, key=lambda x: x["noprp"])["noprp"]
                max_sbj = max(graph_entity_list, key=lambda x: x["nosbj"])["nosbj"]
                gk = 0
                for gel in graph_entity_list:
                    prp_score, sbj_score = 0, 0
                    if max_prp:
                        # better : more props
                        prp_score = 1 * gel["noprp"] / max_prp
                    if max_sbj:
                        # better : less props
                        sbj_score = 0.5 * (1 - gel["nosbj"] / max_sbj)
                    score = prp_score + sbj_score / 2
                    graph_entity_list[gk]["score"] = score
                    gk += 1
                main_entity = (sorted(graph_entity_list, key=lambda d: d["score"], reverse=True))[0]
                self.main_entity_is_creative_work = main_entity.get("creative_work", False)
                if not creative_work_detected:
                    self.logger.info(
                        "FsF-F2-01M : Detected main entity found in RDF graph seems not to be a creative work type"
                    )
                else:
                    self.logger.info("FsF-F2-01M : Detected main entity in RDF -: " + str(main_entity))
            main_entity_item, main_entity_type, main_entity_namespace = (
                main_entity.get("item"),
                main_entity.get("types"),
                main_entity.get("ns"),
            )
        except Exception as ee:
            self.logger.info(
                "FsF-F2-01M : Failed to detect main entity in metadata given as RDF Graph due to error -:" + str(ee)
            )
        return main_entity_item, main_entity_type, main_entity_namespace

    @staticmethod
    def _schemaorg_geo_coordinates(graph, node):
        """schema.org GeoCoordinates / GeoShape of a Place (or the node itself) -> [lon, lat] or [w, s, e, n].

        GeoShape values are 'lat lon' pairs; a box is 'south west north east'."""
        SMA = Namespace("http://schema.org/")

        def value(subject, prop):
            return graph.value(subject, SMA[prop]) or graph.value(subject, SDO[prop])

        for geo in [node, *list(graph.objects(node, SMA.geo)), *list(graph.objects(node, SDO.geo))]:
            if value(geo, "latitude") is not None and value(geo, "longitude") is not None:
                return CoverageHelper.point(value(geo, "longitude"), value(geo, "latitude"))
            for shape in ("box", "polygon", "line", "circle"):
                shape_value = value(geo, shape)
                if shape_value is not None:
                    numbers = re.findall(r"[-+]?\d+\.?\d*", str(shape_value))
                    if shape == "circle":
                        numbers = numbers[:2]
                    return CoverageHelper.envelope(CoverageHelper.pairs(numbers, lat_first=True))
        return None

    @staticmethod
    def get_croissant_field_names(graph, creative_work):
        """Croissant (http://mlcommons.org/croissant/): names of the cr:field (and cr:subField) of the
        cr:recordSet of the dataset; the @id if a field has no name."""
        names = []
        fields = []
        for record_set in graph.objects(creative_work, CROISSANT.recordSet):
            for field in graph.objects(record_set, CROISSANT.field):
                fields.append(field)
                fields.extend(graph.objects(field, CROISSANT.subField))
        for field in fields:
            name = graph.value(field, SDO.name) or graph.value(field, Namespace("http://schema.org/").name)
            if not name and isinstance(field, rdflib.term.URIRef):
                name = str(field).rstrip("/").split("/")[-1]
            if name and str(name) not in names:
                names.append(str(name))
        return names

    @staticmethod
    def get_csvw_column_names(graph, creative_work):
        """Names (csvw:name, else csvw:titles) of the columns of CSVW tables linked by schema:mainEntity or
        schema:about, or of tables the dataset itself describes."""
        column_names = []
        for csvw_ns in ("http://www.w3.org/ns/csvw#", "https://www.w3.org/ns/csvw#"):
            CSVW = Namespace(csvw_ns)
            tables = [creative_work]
            for prop in (SDO.mainEntity, SDO.about):
                tables += list(graph.objects(creative_work, prop))
                tables += list(
                    graph.objects(creative_work, rdflib.term.URIRef(str(prop).replace("https://", "http://")))
                )
            for table in tables:
                for table_schema in graph.objects(table, CSVW.tableSchema):
                    columns = []
                    for column_prop in (CSVW.column, CSVW.columns):
                        for column in graph.objects(table_schema, column_prop):
                            if graph.value(column, RDF.first) is not None:
                                columns.extend(rdflib.collection.Collection(graph, column))
                            else:
                                columns.append(column)
                    for column in columns:
                        name = graph.value(column, CSVW.name) or graph.value(column, CSVW.titles)
                        if name and str(name) not in column_names:
                            column_names.append(str(name))
        return column_names

    def get_schemaorg_metadata(self, graph):

        main_entity_id, main_entity_type, main_entity_namespace = self.get_main_entity(graph)
        creative_work_type = "Dataset"
        if main_entity_id:
            creative_work = main_entity_id
            creative_work_type = main_entity_type
        schema_metadata = {}
        SMA = Namespace("http://schema.org/")
        # use only schema.org properties and create graph using these.
        # is e.g. important in case schema.org is encoded as RDFa and variuos namespaces are used
        # this is tested by namepace elsewhere
        if "schema.org" in str(main_entity_namespace) and not self.main_entity_is_creative_work:
            # e.g. only an Organization or Person: no dataset metadata (#313, #256)
            self.logger.info(
                "FsF-F2-01M : schema.org main entity is not a CreativeWork, core metadata is not taken from it -: "
                + str(main_entity_type)
            )
        elif "schema.org" in str(main_entity_namespace):
            self.main_entity_format = str(SDO)
            # for croissant and bioschemas
            # later add also : list(graph.objects(creative_work, SMA.additionalType)) + list(graph.objects(creative_work, SDO.additionalType)) +
            conforms_tos = list(graph.objects(creative_work, DCTERMS.conformsTo))
            for conforms_to in conforms_tos:
                if "bioschemas" in str(conforms_to) or "croissant" in str(conforms_to):
                    self.namespaces.append(conforms_to)
            schema_metadata = self.get_core_metadata(graph, creative_work, type=creative_work_type)
            # "access_free"
            access_free = graph.value(creative_work, SMA.isAccessibleForFree) or graph.value(
                creative_work, SDO.isAccessibleForFree
            )
            if access_free:
                schema_metadata["access_free"] = access_free
            # object size (total)
            object_size = graph.value(creative_work, SMA.size) or graph.value(creative_work, SDO.size)
            if object_size:
                size_value = graph.value(object_size, SMA.value) or graph.value(object_size, SDO.value)
                if not size_value:
                    size_value = object_size
                schema_metadata["object_size"] = size_value
            # creator
            creator_node = None
            if graph.value(creative_work, SMA.creator):
                creator_node = SMA.creator
            elif graph.value(creative_work, SDO.creator):
                creator_node = SDO.creator
            elif graph.value(creative_work, SMA.author):
                creator_node = SMA.author
            elif graph.value(creative_work, SDO.author):
                creator_node = SDO.author

            if creator_node:
                creators = []
                for creator in graph.objects(creative_work, creator_node):
                    # ordered author lists ("@list") are RDF collections
                    if graph.value(creator, RDF.first) is not None:
                        creators.extend(rdflib.collection.Collection(graph, creator))
                    else:
                        creators.append(creator)
                creator_name = []
                for creator in creators:
                    if isinstance(creator, rdflib.term.Literal):
                        creator_name.append(str(creator))
                        continue
                    name = graph.value(creator, SDO.name) or graph.value(creator, SMA.name)
                    given = graph.value(creator, SDO.givenName) or graph.value(creator, SMA.givenName)
                    family = graph.value(creator, SDO.familyName) or graph.value(creator, SMA.familyName)
                    if not name and family:
                        name = f"{given} {family}" if given else family
                    if name:
                        creator_name.append(str(name))
                if len(creator_name) > 0:
                    schema_metadata["creator"] = creator_name
            distribution = list(graph.objects(creative_work, SMA.distribution)) + list(
                graph.objects(creative_work, SDO.distribution)
            )
            # distribution as hasPart which actually are MediaObjects
            for haspart in list(graph.objects(creative_work, SMA.hasPart)) + list(
                graph.objects(creative_work, SDO.hasPart)
            ):
                if "MediaObject" in str(graph.value(haspart, RDF.type)):
                    distribution.append(haspart)

            schema_metadata["object_content_identifier"] = []
            # Croissant (mlcommons.org): a cr:FileSet describes files inside an archive (glob "includes"); it has
            # no URL of its own and is no data link, its encodingFormat is the format of the enclosed files
            croissant_formats = []
            for dist in distribution:
                if (dist, RDF.type, CROISSANT.FileSet) in graph:
                    for fileset_format in list(graph.objects(dist, SMA.encodingFormat)) + list(
                        graph.objects(dist, SDO.encodingFormat)
                    ):
                        croissant_formats.append(MetaDataCollector.normalize_media_type(fileset_format))
                    continue
                durl = (
                    graph.value(dist, SMA.contentUrl)
                    or graph.value(dist, SMA.url)
                    or graph.value(dist, SDO.contentUrl)
                    or graph.value(dist, SDO.url)
                )
                if not durl:
                    if isinstance(dist, rdflib.term.URIRef):
                        durl = str(dist)
                dtype = (
                    graph.value(dist, SMA.encodingFormat)
                    or graph.value(dist, SDO.encodingFormat)
                    or graph.value(dist, SMA.fileFormat)
                    or graph.value(dist, SDO.fileFormat)
                )
                dsize = (
                    graph.value(dist, SMA.contentSize)
                    or graph.value(dist, SDO.contentSize)
                    or graph.value(dist, SMA.fileSize)
                    or graph.value(dist, SDO.fileSize)
                )
                if durl or dtype or dsize:
                    if dtype:
                        dtype = MetaDataCollector.normalize_media_type(dtype)
                    schema_metadata["object_content_identifier"].append(
                        {
                            "url": str(durl) if durl else None,
                            "type": dtype,
                            "size": str(dsize) if dsize is not None else None,
                        }
                    )

            potential_action = list(graph.objects(creative_work, SMA.potentialAction)) + list(
                graph.objects(creative_work, SDO.potentialAction)
            )
            # ESIP style file offering via SearchAction via PotentialAction
            for potaction in potential_action:
                service_url, service_desc, service_type, url_template = None, None, None, None
                action_target = graph.value(potaction, SMA.target) or graph.value(potaction, SDO.target)
                if not action_target:
                    service_url = graph.value(potaction, SMA.target) or graph.value(potaction, SDO.target)
                else:
                    url_template = graph.value(action_target, SMA.urlTemplate) or graph.value(
                        action_target, SDO.urlTemplate
                    )
                    service_url = (
                        graph.value(action_target, SMA.url) or graph.value(action_target, SDO.url) or url_template
                    )

                    service_type = graph.value(action_target, SMA.contentType) or graph.value(
                        action_target, SDO.contentType
                    )

                if service_url:
                    if service_type:
                        service_type = MetaDataCollector.normalize_media_type(service_type)
                    data_info = {"url": str(service_url), "type": str(service_type)}
                    if url_template:
                        # add a searchaction as service
                        data_info = {
                            "url": str(service_url),
                            "type": str(service_desc),
                            "service": "http - searchAction",
                        }

                    if not isinstance(service_url, rdflib.term.BNode):
                        if not schema_metadata.get("object_content_identifier"):
                            schema_metadata["object_content_identifier"] = []
                        schema_metadata["object_content_identifier"].append(data_info)

            # format(s) of the dataset itself (encodingFormat / fileFormat of the CreativeWork)
            object_formats = []
            for object_format in (
                list(graph.objects(creative_work, SMA.encodingFormat))
                + list(graph.objects(creative_work, SDO.encodingFormat))
                + list(graph.objects(creative_work, SMA.fileFormat))
                + list(graph.objects(creative_work, SDO.fileFormat))
            ):
                if not isinstance(object_format, rdflib.term.BNode):
                    object_format = MetaDataCollector.normalize_media_type(object_format)
                    if object_format not in object_formats:
                        object_formats.append(object_format)
            for object_format in croissant_formats:
                if object_format not in object_formats:
                    object_formats.append(object_format)
            if object_formats:
                schema_metadata["object_format"] = object_formats

            # temporalCoverage (ISO 8601 interval or text), harmonised by the CoverageHelper
            schema_metadata["coverage_temporal"] = []
            for temporal_info in list(graph.objects(creative_work, SMA.temporalCoverage)) + list(
                graph.objects(creative_work, SDO.temporalCoverage)
            ):
                temporal_entry = CoverageHelper.parse_temporal_text(str(temporal_info))
                if temporal_entry:
                    schema_metadata["coverage_temporal"].append(temporal_entry)
            # spatialCoverage: Place with name and geo (GeoCoordinates or GeoShape)
            schema_metadata["coverage_spatial"] = []
            for spatial in (
                list(graph.objects(creative_work, SMA.spatialCoverage))
                + list(graph.objects(creative_work, SDO.spatialCoverage))
                + list(graph.objects(creative_work, SMA.spatial))
                + list(graph.objects(creative_work, SDO.spatial))
            ):
                if isinstance(spatial, rdflib.term.Literal):
                    spatial_entry = CoverageHelper.parse_spatial_text(str(spatial))
                else:
                    spatial_entry = CoverageHelper.spatial_entry(
                        self._schemaorg_geo_coordinates(graph, spatial),
                        graph.value(spatial, SMA.name) or graph.value(spatial, SDO.name),
                    )
                if spatial_entry:
                    schema_metadata["coverage_spatial"].append(spatial_entry)

            schema_metadata["measured_variable"] = []
            for variable in list(graph.objects(creative_work, SMA.variableMeasured)) + list(
                graph.objects(creative_work, SDO.variableMeasured)
            ):
                variablename = graph.value(variable, SMA.name) or graph.value(variable, SDO.name) or None

                if variablename:
                    schema_metadata["measured_variable"].append(variablename)
                else:
                    schema_metadata["measured_variable"].append(variable)
            # CSVW table schema of the dataset (mainEntity / about a csvw:Table): column names (#331)
            if not schema_metadata["measured_variable"]:
                schema_metadata["measured_variable"] = self.get_csvw_column_names(graph, creative_work)
            # Croissant: names of the fields of the record sets (the variables of the data)
            if not schema_metadata["measured_variable"]:
                schema_metadata["measured_variable"] = self.get_croissant_field_names(graph, creative_work)

            # two routes to API services provided by repositories
            # 1) via the schema.org/DataCatalog 'offers' property
            # 2) via the schema.org/Project 'hasofferCatalog' property
            offer_catalog = graph.value(creative_work, SMA.hasOfferCatalog) or graph.value(
                creative_work, SDO.hasOfferCatalog
            )

            data_services = list(graph.objects(creative_work, SMA.offers)) + list(
                graph.objects(creative_work, SDO.offers)
            )

            if offer_catalog:
                data_services.extend(
                    list(graph.objects(offer_catalog, SMA.itemListElement))
                    + list(graph.objects(offer_catalog, SDO.itemListElement))
                )

            schema_metadata["metadata_service"] = []
            for data_service in data_services:
                if offer_catalog:
                    service_rdf_type = graph.value(data_service, RDF.type)
                    service_offer = data_service
                else:
                    service_offer = graph.value(data_service, SMA.itemOffered) or graph.value(
                        data_service, SDO.itemOffered
                    )
                    service_rdf_type = graph.value(service_offer, RDF.type)

                if "WebAPI" in str(service_rdf_type) or "Service" in str(service_rdf_type):
                    service_url = graph.value(service_offer, SMA.url) or graph.value(service_offer, SDO.url)
                    service_type = graph.value(service_offer, SMA.documentation) or graph.value(
                        service_offer, SDO.documentation
                    )
                    schema_metadata["metadata_service"].append({"url": str(service_url), "type": str(service_type)})
        return schema_metadata

    def get_dcat_metadata(self, graph):
        """Get the Data Catalog (DCAT) metadata given RDF graph.

        Parameters
        ----------
        graph : RDF.ConjunctiveGraph
            RDF Conjunctive Graph object

        Returns
        ------
        dict
            a dictionary of Ontology in RDF graph
        """
        dcat_metadata = dict()
        DCAT = Namespace("http://www.w3.org/ns/dcat#")
        CSVW = Namespace("http://www.w3.org/ns/csvw#")
        dcat_root_type = "Dataset"
        datasets = []
        main_entity_id, _main_entity_type, _main_entity_namespace = self.get_main_entity(graph)
        if main_entity_id:
            if dcat_root_type == "Catalog":
                self.logger.info(
                    "FsF-F2-01M : Main entity type seems to be a DCAT Catalog, checking for associated Datasets"
                )
                datasets = list(graph.objects(main_entity_id, DCAT.Dataset))
                if len(datasets) > 0:
                    self.logger.info(
                        "FsF-F2-01M : Found at least one DCAT Dataset enclosed in the DCAT Catalog, will take the first one for the analysis"
                    )
                    dcat_root_type = "Dataset"
            if not datasets:
                datasets = list(graph[: RDF.type : DCAT[dcat_root_type]])
        _table = list(graph[: RDF.type : CSVW.Column])  # TODO: not evaluated yet
        if len(datasets) > 1:
            self.logger.info("FsF-F2-01M : Found more than one DCAT Dataset description, will use first one")
        if len(datasets) > 0:
            self.main_entity_format = str(DCAT)
            dcat_metadata = self.get_core_metadata(graph, datasets[0], type=dcat_root_type)
            # distribution
            distribution = graph.objects(datasets[0], DCAT.distribution)
            # TODO: do something (check for table headers) with the table here..
            dcat_metadata["object_content_identifier"] = []
            for dist in distribution:
                dtype, durl, dsize, dservice = None, None, None, None
                if not (
                    graph.value(dist, DCAT.accessURL)
                    or graph.value(dist, DCAT.downloadURL)
                    or graph.value(dist, DCAT.accessService)
                ):
                    # retrieved beforehand via RequestHelper in retrieve_remote_dcat_distributions()
                    try:
                        distgraph = self.remote_dcat_distributions.get(str(dist))
                        if distgraph is None:
                            self.logger.info(
                                "FsF-F2-01M : No remote DCAT distribution description available for -: " + str(dist)
                            )
                            durl = str(dist)
                        else:
                            extdist = list(distgraph[: RDF.type : DCAT.Distribution])
                            # downloadURL is the file; accessURL is often the landing page (DCAT-AP)
                            durl = distgraph.value(extdist[0], DCAT.downloadURL) or distgraph.value(
                                extdist[0], DCAT.accessURL
                            )
                            dsize = distgraph.value(extdist[0], DCAT.byteSize)
                            dtype = (
                                distgraph.value(extdist[0], DCAT.mediaType)
                                or distgraph.value(extdist[0], DC.format)
                                or distgraph.value(extdist[0], DCTERMS.format)
                            )
                            self.logger.info(
                                "FsF-F2-01M : Found DCAT distribution URL info from remote location -:" + str(durl)
                            )
                    except Exception:
                        self.logger.info(
                            "FsF-F2-01M : Failed to retrieve DCAT distributions from remote location -:" + str(dist)
                        )
                        durl = str(dist)
                elif graph.value(dist, DCAT.accessService):
                    for dcat_service in graph.objects(dist, DCAT.accessService):
                        durl = graph.value(dcat_service, DCAT.endpointURL)
                        dtype = graph.value(dcat_service, DCTERMS.conformsTo)
                        dservice = graph.value(dcat_service, DCAT.endpointDescription)
                else:
                    # downloadURL is the file; accessURL is often the landing page (DCAT-AP)
                    durl = graph.value(dist, DCAT.downloadURL) or graph.value(dist, DCAT.accessURL)

                    # taking only one just to check if licence is available and not yet set
                    if not dcat_metadata.get("license"):
                        dcat_metadata["license"] = graph.value(dist, DCTERMS.license)
                    # TODO: check if this really works..
                    if not dcat_metadata.get("access_rights"):
                        dcat_metadata["access_rights"] = graph.value(dist, DCTERMS.accessRights) or graph.value(
                            dist, DCTERMS.rights
                        )
                    dtype = (
                        graph.value(dist, DCAT.mediaType)
                        or graph.value(dist, DC.format)
                        or graph.value(dist, DCTERMS.format)
                    )
                    dsize = graph.value(dist, DCAT.byteSize)
                if durl or dtype or dsize:
                    if dtype:
                        dtype = MetaDataCollector.normalize_media_type(dtype)
                    dcat_metadata["object_content_identifier"].append(
                        {
                            "url": str(durl) if durl else None,
                            "type": dtype,
                            "size": str(dsize) if dsize is not None else None,
                            "service": str(dservice) if dservice is not None else None,
                        }
                    )

            if dcat_metadata["object_content_identifier"]:
                self.logger.info(
                    "FsF-F3-01M : Found data links in DCAT.org metadata -: "
                    + str(dcat_metadata["object_content_identifier"])
                )
            # metadata services
            data_services = graph.objects(datasets[0], DCAT.service)
            dcat_metadata["metadata_service"] = []
            for data_service in data_services:
                service_url = graph.value(data_service, DCAT.endpointURL)
                service_type = graph.value(data_service, DCTERMS.conformsTo)
                dcat_metadata["metadata_service"].append({"url": str(service_url), "type": str(service_type)})
            # spatial and temporal coverage (DCAT-AP: dct:Location, dct:PeriodOfTime), harmonised by the CoverageHelper
            dcat_metadata["coverage_spatial"] = []
            for spatial in graph.objects(datasets[0], DCTERMS.spatial):
                spatial_entry = self.parse_dcat_spatial(graph, spatial)
                if spatial_entry:
                    dcat_metadata["coverage_spatial"].append(spatial_entry)
            dcat_metadata["coverage_temporal"] = []
            for temporal in graph.objects(datasets[0], DCTERMS.temporal):
                temporal_entry = self.parse_dcat_temporal(graph, temporal)
                if temporal_entry:
                    dcat_metadata["coverage_temporal"].append(temporal_entry)
        return dcat_metadata

    def parse_dcat_spatial(self, graph, spatial):
        """Parse a dct:spatial value: a dct:Location (name, locn:geometry, dcat:bbox, dcat:centroid with WKT or
        GeoJSON literals or a geometry node with geosparql:asWKT / asGeoJSON), a literal (DCSV, WKT or place name)
        or a URI (e.g. a GeoNames IRI, kept as name).

        Returns
        ------
        dict
            {"name": ..., "coordinates": [...]} in the format of the CoverageHelper, or None
        """
        LOCN = Namespace("http://www.w3.org/ns/locn#")
        DCAT = Namespace("http://www.w3.org/ns/dcat#")
        GSP = Namespace("http://www.opengis.net/ont/geosparql#")
        if isinstance(spatial, rdflib.term.Literal):
            return CoverageHelper.parse_spatial_text(str(spatial))
        spatial_name = (
            graph.value(spatial, LOCN.geographicName)
            or graph.value(spatial, SKOS.prefLabel)
            or graph.value(spatial, RDFS.label)
            or graph.value(spatial, DCTERMS.title)
        )
        coordinates = None
        for prop in (DCAT.bbox, LOCN.geometry, DCAT.centroid):
            for geometry in graph.objects(spatial, prop):
                if not isinstance(geometry, rdflib.term.Literal):
                    geometry = graph.value(geometry, GSP.asWKT) or graph.value(geometry, GSP.asGeoJSON) or geometry
                coordinates = CoverageHelper.parse_wkt(str(geometry))
                if coordinates:
                    break
            if coordinates:
                break
        if not spatial_name and not coordinates and isinstance(spatial, rdflib.term.URIRef):
            spatial_name = str(spatial)
        return CoverageHelper.spatial_entry(coordinates, spatial_name)

    def parse_dcat_temporal(self, graph, temporal):
        """Parse a dct:temporal value: a dct:PeriodOfTime with dcat:startDate/endDate, schema:startDate/endDate
        or time:hasBeginning/hasEnd, or a literal (ISO 8601 interval, DCSV period, date)."""
        DCAT = Namespace("http://www.w3.org/ns/dcat#")
        TIME = Namespace("http://www.w3.org/2006/time#")
        SMA = Namespace("http://schema.org/")
        if isinstance(temporal, rdflib.term.Literal):
            return CoverageHelper.parse_temporal_text(str(temporal))

        def instant(node):
            if node is None or isinstance(node, rdflib.term.Literal):
                return node
            return (
                graph.value(node, TIME.inXSDDate)
                or graph.value(node, TIME.inXSDDateTimeStamp)
                or graph.value(node, TIME.inXSDDateTime)
                or graph.value(node, TIME.inXSDgYear)
            )

        start = (
            graph.value(temporal, DCAT.startDate)
            or graph.value(temporal, SDO.startDate)
            or graph.value(temporal, SMA.startDate)
            or instant(graph.value(temporal, TIME.hasBeginning))
        )
        end = (
            graph.value(temporal, DCAT.endDate)
            or graph.value(temporal, SDO.endDate)
            or graph.value(temporal, SMA.endDate)
            or instant(graph.value(temporal, TIME.hasEnd))
        )
        name = graph.value(temporal, RDFS.label) or graph.value(temporal, SKOS.prefLabel)
        return CoverageHelper.temporal_entry(start, end, name)
