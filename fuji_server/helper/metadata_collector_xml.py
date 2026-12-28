# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import re

from idutils import is_url, is_urn
from lxml import etree

from fuji_server.helper.coverage_helper import CoverageHelper
from fuji_server.helper.metadata_collector import (
    EVIDENCE_ROOT,
    EVIDENCE_SECONDARY,
    MetaDataCollector,
    MetadataFormats,
    MetadataOfferingMethods,
)
from fuji_server.helper.metadata_mapper import Mapper
from fuji_server.helper.mime_helper import content_type_family
from fuji_server.helper.request_helper import AcceptTypes

# mapped properties whose XML elements are kept for the coverage parsing
COVERAGE_TREE_PROPERTIES = ["coverage_spatial_coordinates", "coverage_temporal_dates"]


class MetaDataCollectorXML(MetaDataCollector):
    """
    A class to collect the  XML metadata given the data. This class is child class of MetadataCollector.

    ...

    Attributes
    ----------
    target_url : str
        Target URL of the metadata
    link_type : str
        Link type of XML

    Methods
    --------
    parse_metadata()
        Method to parse the  XML metadata given the data
    get_mapped_xml_metadata(tree, mapping)
        Get mapped xml metadata

    """

    def __init__(self, loggerinst, target_url=None, link_type="linked", pref_mime_type=None):
        """
        Parameters
        ----------
        mapping : Mapper
            Mapper to metedata sources
        loggerinst : logging.Logger
            Logger instance
        link_type : str, optional
            Link Type, from MetadataOfferigMethods enum
        pref_mime_type : str, optional
            Preferred mime type, e.g. specific XML format
        """
        super().__init__(logger=loggerinst)
        self.target_url = target_url
        self.link_type = link_type
        self.pref_mime_type = pref_mime_type
        self.is_xml = False
        # RDF/XML (root element rdf:RDF): not parsed here, see MetadataHarvester._fetch_linked_xml
        self.is_rdf_xml = False
        self.accept_type = AcceptTypes.xml

    def getAllURIs(self, metatree):
        """URLs and URNs given as text or attribute value, without those of the schema (xsi:schemaLocation)"""
        founduris = []
        try:
            # all text element values
            elr = metatree.xpath("//text()")
            for el in elr:
                if str(el).strip():
                    if el not in founduris:
                        if is_url(el) or is_urn(el):
                            founduris.append(str(el))
            # all attribute values
            alr = metatree.xpath("//@*[namespace-uri() != 'http://www.w3.org/2001/XMLSchema-instance']")
            for al in alr:
                if al not in founduris:
                    if is_url(al) or is_urn(al):
                        founduris.append(str(al))
            founduris = list(set(founduris))
            # xpath
            # //text()
            # //@*
        except Exception as e:
            self.logger.debug(f"FsF-F2-01M : getAllURIs XML error -: {e}")
        return founduris

    async def parse_metadata(self):
        """Parse the XML metadata from the data.

        Returns
        ------
        str
            a string of source name
        dict
            a dictionary of XML metadata
        """
        xml_metadata = None
        xml_mapping = None
        metatree = None
        envelope_namespaces = []
        envelope_root_namespace = None  # envelope which is itself a metadata standard (METS)
        envelope_metadata = {}

        XSI = "http://www.w3.org/2001/XMLSchema-instance"
        root_element = ""

        if self.link_type == MetadataOfferingMethods.TYPED_LINKS:
            source_name = self.getEnumSourceNames().XML_TYPED_LINKS
        elif self.link_type == MetadataOfferingMethods.CONTENT_NEGOTIATION:
            source_name = self.getEnumSourceNames().XML_NEGOTIATED
        else:
            source_name = self.getEnumSourceNames().XML_TYPED_LINKS
        if not self.target_url:
            self.logger.info("FsF-F2-01M : No URL given to retrieve XML metadata from")
            return source_name, None
        # only successful responses are returned, pref_mime_type is added to the Accept header by request()
        response = await self.request(self.target_url)
        if response is not None:
            # declared type, or the detected one if the declared type is generic or wrong (e.g. XML sent as
            # text/plain, an HTML page sent as application/xml)
            content_type = self.parsing_content_type() or ""
            self.logger.info(f"FsF-F2-01M : Trying to extract/parse XML metadata from URL -: {self.target_url}")
            if content_type_family(content_type) != "xml":  # application/xml, text/xml, application/...+xml
                self.logger.info("FsF-F2-01M : Expected XML but content negotiation responded -: " + content_type)
            else:
                try:
                    parser = etree.XMLParser(strip_cdata=False, recover=True)
                    tree = etree.XML(response.content, parser)
                    root_element = tree.tag
                    self.is_xml = True
                    self.metadata_format = MetadataFormats.XML
                    if root_element == "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}RDF":
                        # RDF/XML is handled by the RDF collector
                        self.is_xml = False
                        self.is_rdf_xml = True
                        self.metadata_format = MetadataFormats.RDF
                        self.logger.info("FsF-F2-01M : Expected XML but found RDF/XML (root element rdf:RDF)")
                    elif root_element.endswith("}OAI-PMH"):
                        self.logger.info(
                            "FsF-F2-01M : Found OAI-PMH type XML envelope, unpacking 'metadata' element for further processing"
                        )
                        metatree = tree.find(".//{*}metadata/*")
                    elif root_element.endswith("}mets"):
                        self.logger.info(
                            "FsF-F2-01M : Found METS type XML envelope, unpacking all 'xmlData' elements for further processing"
                        )
                        envelope_metadata = self.get_mapped_xml_metadata(tree, Mapper.XML_MAPPING_METS.value)
                        # unlike the other envelopes METS is itself a metadata standard (files, structure)
                        envelope_namespaces = self.get_record_namespaces(tree)
                        envelope_root_namespace = tree.tag[1:].split("}", 1)[0] if tree.tag.startswith("{") else None
                        metatree = tree.find(".//{*}dmdSec/{*}mdWrap/{*}xmlData/*")
                    elif root_element.endswith("}GetRecordsResponse"):
                        self.logger.info(
                            "FsF-F2-01M : Found OGC CSW GetRecords type XML envelope, unpacking 'SearchResults' element for further processing"
                        )
                        metatree = tree.find(".//{*}SearchResults/*")
                    elif root_element.endswith("}GetRecordByIdResponse"):
                        self.logger.info(
                            "FsF-F2-01M : Found OGC CSW GetRecordByIdResponse type XML envelope, unpacking metadata element for further processing"
                        )
                        metatree = tree.find(".//*")
                    elif root_element.endswith("}DIDL"):
                        self.logger.info(
                            "FsF-F2-01M : Found DIDL (MPEG21) type XML envelope, unpacking metadata element for further processing"
                        )
                        metatree = tree.find(".//{*}Item/{*}Component/{*}Resource/*")
                    elif root_element.lower() == "html":
                        self.logger.info("FsF-F2-01M : Found HTML document not XML based on root tag")
                    else:
                        metatree = tree
                    # oai_datacite (DataCite's OAI-PMH format), also inside an OAI-PMH response: the DataCite
                    # record is in its payload element
                    if (
                        metatree is not None
                        and isinstance(metatree.tag, str)
                        and metatree.tag.endswith("}oai_datacite")
                    ):
                        self.logger.info(
                            "FsF-F2-01M : Found oai_datacite type XML envelope, unpacking 'payload' element for further processing"
                        )
                        metatree = metatree.find("{*}payload/*")
                except Exception as e:
                    self.logger.info("FsF-F2-01M : XML parsing failed -: E: " + str(e))
                if metatree is not None and root_element.lower() != "html":
                    self.logger.info(
                        "FsF-F2-01M : Found some XML properties, trying to identify (domain) specific format to parse"
                    )
                    root_namespace = None
                    nsmatch = re.match(r"^\{(.+)\}(.+)$", metatree.tag)
                    # only the unpacked record counts, not an envelope around it (OAI-PMH, CSW, DIDL ...):
                    # its namespaces and schema locations are not those of the metadata standard
                    schema_locations = set(
                        metatree.xpath("descendant-or-self::*/@xsi:schemaLocation", namespaces={"xsi": XSI})
                    )
                    for schema_location in schema_locations:
                        self.namespaces.extend(re.split(r"\s", re.sub(r"\s+", r" ", schema_location.strip())))
                    for el_ns in self.get_record_namespaces(metatree) + envelope_namespaces:
                        if el_ns not in self.namespaces:
                            self.namespaces.append(el_ns)
                    if nsmatch:
                        root_namespace = nsmatch[1]
                        root_element = nsmatch[2]
                        # put the root namespace at the start f list
                        self.namespaces.insert(0, root_namespace)
                    # namespaces added by the format detection below determine the document (root evidence)
                    detected_from = len(self.namespaces)
                    if root_element == "codeBook":
                        xml_mapping = Mapper.XML_MAPPING_DDI_CODEBOOK.value
                        self.logger.info("FsF-F2-01M : Identified DDI codeBook XML based on root tag")
                        self.namespaces.append("ddi:codebook:2_5")
                    elif root_element in ["StudyUnit", "DDIInstance"]:
                        xml_mapping = Mapper.XML_MAPPING_DDI_STUDYUNIT.value
                        self.logger.info("FsF-F2-01M : Identified DDI StudyUnit XML based on root tag")
                        self.namespaces.append("ddi:studyunit:3_2")
                    elif root_element == "CMD":
                        xml_mapping = Mapper.XML_MAPPING_CMD.value
                        self.logger.info("FsF-F2-01M : Identified Clarin CMDI XML based on root tag")
                        self.namespaces.append("http://www.clarin.eu/cmd/")
                    elif root_element == "DIF":
                        xml_mapping = Mapper.XML_MAPPING_DIF.value
                        self.logger.info(
                            "FsF-F2-01M : Identified Directory Interchange Format (DIF) XML based on root tag"
                        )
                        self.namespaces.append("http://gcmd.gsfc.nasa.gov/Aboutus/xml/dif/")
                    elif root_element == "dc" or any(
                        "http://dublincore.org/schemas/xmls/" in s for s in self.namespaces
                    ):
                        xml_mapping = Mapper.XML_MAPPING_DUBLIN_CORE.value
                        self.logger.info("FsF-F2-01M : Identified Dublin Core XML based on root tag or namespace")
                        self.namespaces.append("http://purl.org/dc/elements/1.1/")
                    elif root_element == "mods":
                        xml_mapping = Mapper.XML_MAPPING_MODS.value
                        self.logger.info("FsF-F2-01M : Identified MODS XML based on root tag")
                        self.namespaces.append("http://www.loc.gov/mods/")
                    elif root_element == "eml":
                        xml_mapping = Mapper.XML_MAPPING_EML.value
                        self.logger.info("FsF-F2-01M : Identified EML XML based on root tag")
                        self.namespaces.append("eml://ecoinformatics.org/eml-2.0.0")
                    elif root_element in ["MD_Metadata", "MI_Metadata"]:
                        xml_mapping = Mapper.XML_MAPPING_GCMD_ISO.value
                        self.logger.info("FsF-F2-01M : Identified ISO 19115 XML based on root tag")
                        self.namespaces.append("http://www.isotc211.org/2005/gmd")
                    elif root_element == "rss":
                        self.logger.info("FsF-F2-01M : Identified RSS/GEORSS XML based on root tag")
                        self.namespaces.append("http://www.georss.org/georss/")
                    elif root_element == "ead":
                        xml_mapping = Mapper.XML_MAPPING_EAD.value
                        self.logger.info("FsF-F2-01M : Identified EAD XML based on root tag")
                        self.namespaces.append("http://ead3.archivists.org/schema/")
                    elif root_element == "TEI":
                        xml_mapping = Mapper.XML_MAPPING_TEI.value
                        self.logger.info("FsF-F2-01M : Identified TEI XML based on root tag")
                        self.namespaces.append("http://www.tei-c.org/ns/1.0")
                    elif root_element == "Spase":
                        xml_mapping = Mapper.XML_MAPPING_SPASE.value
                        self.namespaces.append("http://www.spase-group.org/data/schema")
                        self.logger.info("FsF-F2-01M : Identified SPASE XML based on root tag")
                    elif root_namespace:
                        if "datacite.org/schema" in root_namespace:
                            xml_mapping = Mapper.XML_MAPPING_DATACITE.value
                            self.logger.info("FsF-F2-01M : Identified DataCite XML based on namespace")
                    self.set_xml_standard_evidence(
                        [root_namespace, envelope_root_namespace, *self.namespaces[detected_from:]], schema_locations
                    )
                    linkeduris = self.getAllURIs(metatree)
                    self.setLinkedNamespaces(linkeduris)
                    if xml_mapping is None:
                        self.logger.info("FsF-F2-01M : Could not identify (domain) specific XML format to parse")
                elif self.is_xml:
                    self.logger.info(
                        "FsF-F2-01M : Could not find XML properties, could not identify specific XML format to parse"
                    )
        if xml_mapping and metatree is not None:
            xml_metadata = self.get_mapped_xml_metadata(metatree, xml_mapping)

        if envelope_metadata and xml_metadata:
            for envelope_key, envelope_values in envelope_metadata.items():
                if not xml_metadata.get(envelope_key):
                    xml_metadata[envelope_key] = envelope_values
                elif envelope_key == "object_content_identifier" and isinstance(envelope_values, list):
                    # data links of the envelope (METS fileSec: URL and MIMETYPE) complete those of the
                    # wrapped record (e.g. MODS location/url without type)
                    contents = xml_metadata[envelope_key]
                    contents = contents if isinstance(contents, list) else [contents]
                    by_url = {c.get("url"): c for c in contents if isinstance(c, dict)}
                    for envelope_content in envelope_values:
                        if not isinstance(envelope_content, dict):
                            continue
                        known = by_url.get(envelope_content.get("url"))
                        if known is None:
                            contents.append(envelope_content)
                        else:
                            for k, v in envelope_content.items():
                                if v and not known.get(k):
                                    known[k] = v
                    xml_metadata[envelope_key] = contents

        # delete empty properties
        if xml_metadata:
            xml_metadata = {k: v for k, v in xml_metadata.items() if v}

        if xml_metadata:
            self.logger.info("FsF-F2-01M : Found some metadata in XML -: " + (str(xml_metadata.keys())))
        else:
            self.logger.info("FsF-F2-01M : Could not identify metadata properties in XML")
        return source_name, xml_metadata

    def set_xml_standard_evidence(self, root_namespaces, schema_locations):
        """root: namespace of the record's root element, of an envelope which is itself a standard (METS),
        namespaces of the detected format, and the schema locations given for these namespaces;
        secondary: all other namespaces and schema locations of the record."""
        root = [ns for ns in root_namespaces if ns]
        for schema_location in schema_locations:
            pairs = re.split(r"\s+", schema_location.strip())
            for ns, location in zip(pairs[0::2], pairs[1::2]):
                if ns in root:
                    root.append(location)
        self.add_standard_evidence(root, EVIDENCE_ROOT)
        self.add_standard_evidence(self.namespaces, EVIDENCE_SECONDARY)

    def get_tree_property_list(self, propcontent):
        res = []
        if isinstance(propcontent, list):
            if len(propcontent) == 1:
                if propcontent[0].get("attribute"):
                    res = propcontent[0].get("tree").attrib.get(propcontent[0].get("attribute"))
                elif len(propcontent[0].get("tree")) == 0:
                    res = propcontent[0].get("tree").text
                else:
                    res = etree.tostring(propcontent[0].get("tree"), method="text", encoding="unicode")
                    res = re.sub(r"\s+", " ", res)
                    res = res.strip()
                res = [res]
            else:
                for propelem in propcontent:
                    if propelem.get("attribute"):
                        res.append(propelem.get("tree").attrib.get(propelem.get("attribute")))
                    elif len(propelem.get("tree")) == 0:
                        res.append(propelem.get("tree").text)
                    else:
                        resprop = etree.tostring(propelem.get("tree"), method="text", encoding="unicode")
                        resprop = re.sub(r"\s+", " ", resprop)
                        resprop = resprop.strip()
                        res.append(resprop)
        return res

    def path_query(self, mappath, tree):
        pathdef = mappath.split("@@")
        attribute = None
        if len(pathdef) > 1:
            attribute = pathdef[1]
            if ":" in attribute:
                if attribute.split(":")[0] == "xlink":
                    attribute = "{http://www.w3.org/1999/xlink}" + attribute.split(":")[1]
                elif attribute.split(":")[0] == "xml":
                    attribute = "{http://www.w3.org/XML/1998/namespace}" + attribute.split(":")[1]
        try:
            subtrees = tree.findall(pathdef[0])
        except Exception as e:
            subtrees = []
            self.logger.debug(f"FsF-F2-01M : XML XPATH error -: {e} {pathdef[0]}")
        return subtrees, attribute

    @staticmethod
    def get_record_namespaces(record):
        """Namespaces of an XML record: those its elements and attributes use plus those declared
        within it. Namespaces declared only on an envelope around the record are left out."""
        namespaces = []

        def add(uri):
            if uri and uri not in namespaces:
                namespaces.append(uri)

        for el in record.iter():
            if not isinstance(el.tag, str):
                continue
            add(etree.QName(el).namespace)
            for attr in el.attrib:
                add(etree.QName(attr).namespace)
            parent = el.getparent()
            inherited = parent.nsmap if parent is not None else {}
            for prefix, uri in el.nsmap.items():
                if inherited.get(prefix) != uri:
                    add(uri)
        return namespaces

    def get_mapped_xml_metadata(self, tree, mapping):
        """Get the mapped XML metadata.

        Parameters
        ----------
        tree
            XML Tree
        mapping
            Mapping object

        Returns
        ------

        dict
            a dictionary of mapped XML metadata
        """
        res = dict()
        coverage_trees = {}
        # make sure related_resources are not listed in the mapping dict instead related_resource_Reltype has to be used
        res["related_resources"] = []
        for prop in mapping:
            res[prop] = []
            if isinstance(mapping.get(prop).get("path"), list):
                pathlist = mapping.get(prop).get("path")
            else:
                pathlist = [mapping.get(prop).get("path")]

            propcontent = []
            path_no = 0
            # in case a fixed value is given in mapping
            if mapping.get(prop).get("value"):
                res[prop] = [mapping.get(prop).get("value")]
            # in case an element property is required:cehck the name of the element
            elif mapping.get(prop).get("element"):
                el_path = mapping.get(prop).get("element")
                el = tree.find(el_path)
                # lxml elements are falsy when they have no children -> compare with None
                if el is not None:
                    res[prop] = el.tag
            # otherwise as xpath is checked
            else:
                for mappath in pathlist:
                    found_before = len(propcontent)
                    subtrees, attribute = self.path_query(mappath, tree)
                    for subtree in subtrees:
                        if mapping.get(prop).get("subpath"):
                            subpathdict = mapping.get(prop).get("subpath")
                            if isinstance(subpathdict, list):
                                if len(subpathdict) > path_no:
                                    subpathdict = subpathdict[path_no]
                                else:
                                    subpathdict = subpathdict[0]
                            else:
                                subpathdict = subpathdict
                            for subprop, subpath in subpathdict.items():
                                if not res.get(prop + "_" + subprop):
                                    res[prop + "_" + subprop] = []
                                subsubtrees, subattribute = self.path_query(subpath, subtree)
                                if not subsubtrees:
                                    subsubtrees = [etree.Element("none")]
                                    subattribute = None
                                subpropcontent = [{"tree": subsubtrees[0], "attribute": subattribute}]
                                if subpropcontent:
                                    res[prop + "_" + subprop].extend(self.get_tree_property_list(subpropcontent))
                        else:
                            propcontent.append({"tree": subtree, "attribute": attribute})
                        if propcontent:
                            res[prop] = self.get_tree_property_list(propcontent)
                    path_no += 1
                    # "first_match": the paths are alternatives in order of preference, stop at the first path
                    # that yields a non-empty value (e.g. an element without the requested attribute does not count)
                    if mapping.get(prop).get("first_match"):
                        if mapping.get(prop).get("subpath"):
                            if subtrees:
                                break
                        elif any(str(v).strip() for v in self.get_tree_property_list(propcontent[found_before:]) if v):
                            break
                        else:
                            del propcontent[found_before:]
                            res[prop] = self.get_tree_property_list(propcontent) if propcontent else []
            # coverage is parsed from the elements themselves (the meaning of a value depends on its element name)
            if prop in COVERAGE_TREE_PROPERTIES:
                coverage_trees[prop] = list(propcontent)

        # related resources
        for kres, vres in res.items():
            if vres:
                if kres.startswith("related_resource") and "related_resource_type" not in kres:
                    if isinstance(vres, str):
                        vres = [vres]
                    reltype = kres[17:]
                    if not reltype:
                        reltype = "related"
                    ri = 0
                    for relres in vres:
                        if relres:
                            if res.get("related_resource_type"):
                                if ri < len(res["related_resource_type"]):
                                    reltype = res["related_resource_type"][ri]
                            relres = re.sub(r"[\n\t]*", "", str(relres)).strip()
                        if relres and reltype:
                            res["related_resources"].append({"related_resource": relres, "relation_type": reltype})
                        ri += 1
        # publisher
        if res.get("publisher_name") or res.get("publisher_url"):
            res["publisher"] = []
            if res.get("publisher_name"):
                if not isinstance(res["publisher_name"], list):
                    res["publisher_name"] = [res["publisher_name"]]
            if res.get("publisher_url"):
                if not isinstance(res["publisher_url"], list):
                    res["publisher_url"] = [res["publisher_url"]]
            pi = 0
            for _publisher_info in res.get("publisher_name") or res.get("publisher_url"):
                publisher_name = None
                publisher_url = None
                if res.get("publisher_name"):
                    if pi < len(res["publisher_name"]):
                        publisher_name = res["publisher_name"][pi]
                if res.get("publisher_url"):
                    if pi < len(res["publisher_url"]):
                        publisher_url = res["publisher_url"][pi]
                res["publisher"].append({"name": publisher_name, "url": publisher_url})
                pi += 1
            res.pop("publisher_name", None)
            res.pop("publisher_id", None)
            res.pop("publisher_url", None)

        # object_content_identifiers
        if res.get("object_content_identifier_url"):
            res["object_content_identifier"] = []
            if not isinstance(res["object_content_identifier_url"], list):
                res["object_content_identifier_url"] = [res["object_content_identifier_url"]]
            ci = 0
            for content_url in res["object_content_identifier_url"]:
                content_size = None
                content_type = None
                content_service = None
                if res.get("object_content_identifier_size"):
                    if ci < len(res["object_content_identifier_size"]):
                        content_size = res["object_content_identifier_size"][ci]
                if res.get("object_content_identifier_type"):
                    if ci < len(res["object_content_identifier_type"]):
                        content_type = res["object_content_identifier_type"][ci]
                if res.get("object_content_identifier_service"):
                    if ci < len(res["object_content_identifier_service"]):
                        if "WWW:LINK" not in str(
                            res["object_content_identifier_service"][ci]
                        ) and "www.w3.org/TR/xlink" not in str(res["object_content_identifier_service"][ci]):
                            content_service = res["object_content_identifier_service"][ci]
                res["object_content_identifier"].append(
                    {"url": content_url, "size": content_size, "type": content_type, "service": content_service}
                )
                ci += 1
            res.pop("object_content_identifier_type", None)
            res.pop("object_content_identifier_size", None)
            res.pop("object_content_identifier_url", None)
            res.pop("object_content_identifier_service", None)
        # coverage, harmonised by the CoverageHelper (see there for the format)
        temporal_entries = []
        for content in coverage_trees.get("coverage_temporal_dates", []):
            temporal_entries.append(CoverageHelper.temporal_from_xml(content["tree"], content.get("attribute")))
        temporal_entries = CoverageHelper.merge_periods(temporal_entries)
        temporal_names = res.get("coverage_temporal_name") or []
        if not isinstance(temporal_names, list):
            temporal_names = [temporal_names]
        for ci, temporal_name in enumerate(temporal_names):
            if not temporal_name:
                continue
            if ci < len(temporal_entries):
                temporal_entries[ci].setdefault("name", str(temporal_name).strip())
            else:
                temporal_entries.append({"name": str(temporal_name).strip()})
        if temporal_entries:
            res["coverage_temporal"] = temporal_entries
        res.pop("coverage_temporal_dates", None)
        res.pop("coverage_temporal_name", None)

        spatial_coordinates = [
            CoverageHelper.spatial_from_xml(content["tree"])
            for content in coverage_trees.get("coverage_spatial_coordinates", [])
        ]
        spatial_coordinates = [c for c in spatial_coordinates if c]
        spatial_names = res.get("coverage_spatial_name") or []
        if not isinstance(spatial_names, list):
            spatial_names = [spatial_names]
        spatial_names = [str(n).strip() for n in spatial_names if n and str(n).strip()]
        spatial_entries = []
        for ci in range(max(len(spatial_coordinates), len(spatial_names))):
            entry = CoverageHelper.spatial_entry(
                spatial_coordinates[ci] if ci < len(spatial_coordinates) else None,
                spatial_names[ci] if ci < len(spatial_names) else None,
            )
            if entry:
                spatial_entries.append(entry)
        if spatial_entries:
            res["coverage_spatial"] = spatial_entries
        res.pop("coverage_spatial_coordinates", None)
        res.pop("coverage_spatial_name", None)

        return res
