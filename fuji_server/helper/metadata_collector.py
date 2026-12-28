# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT
import enum
import logging
import re

from urlextract import URLExtract

from fuji_server.helper import metadata_mapper
from fuji_server.helper.linked_vocab_helper import LinkedVocabHelper
from fuji_server.helper.metadata_mapper import Mapper
from fuji_server.helper.mime_helper import GENERIC_TYPES, TYPES_WITHOUT_FAMILY, is_content_type_conflict
from fuji_server.helper.preprocessor import Preprocessor

_url_extractor = None


def _get_url_extractor():
    # URLExtract loads/parses its TLD list on construction -> create it only once per process
    global _url_extractor
    if _url_extractor is None:
        _url_extractor = URLExtract()
    return _url_extractor


class MetadataFormats(enum.Enum):
    HTML = {"label": "HTML", "acronym": "html"}
    XHTML = {"label": "XHTML", "acronym": "xhtml"}
    XML = {"label": "XML", "acronym": "xml"}
    RDF = {"label": "RDF", "acronym": "rdf"}
    RDFA = {"label": "RDFa", "acronym": "rdfa"}
    JSON = {"label": "JSON", "acronym": "json"}
    JSONLD = {"label": "JSON-LD", "acronym": "json-ld"}
    MICRODATA = {"label": "MICRODATA", "acronym": "microdata"}
    TEXT = {"label": "Text", "acronym": "text"}
    # values of signposting links (HTTP Link header, linkset) and typed links (HTML head)
    LINKS = {"label": "HTTP Link", "acronym": "links"}

    def acronym(self):
        return self.value.get("acronym")

    def label(self):
        return self.value.get("label")


class MetadataOfferingMethods(enum.Enum):
    META_TAGS = {"label": "HTML META Tags", "acronym": "meta_tag"}
    JSON_IN_HTML = {"label": "Embedded JSON-LD in HTML", "acronym": "json_in_html"}
    MICRODATA = {"label": "Microdata", "acronym": "microdata"}
    RDFA = {"label": "RDFa", "acronym": "rdfa"}
    TYPED_LINKS = {"label": "Typed Links", "acronym": "typed_links"}
    SIGNPOSTING = {"label": "Signposting Links", "acronym": "signposting"}
    CONTENT_NEGOTIATION = {"label": "Content Negotiation", "acronym": "content_negotiation"}

    def acronym(self):
        return self.value.get("acronym")

    def label(self):
        return self.value.get("label")


# Using enum class create enumerations of metadata sources
class MetadataSources(enum.Enum):
    """ "Enum class to enumerate metadata sources."""

    HIGHWIRE_EPRINTS_EMBEDDED = {
        "method": MetadataOfferingMethods.META_TAGS,
        "label": "Embedded Highwire or Eprints",
        "acronym": "highwire-eprints-html",
        "format": MetadataFormats.HTML,
    }
    DUBLINCORE_EMBEDDED = {
        "method": MetadataOfferingMethods.META_TAGS,
        "label": "Embedded DublinCore",
        "acronym": "dublincore-html",
        "format": MetadataFormats.XHTML,
    }
    OPENGRAPH_EMBEDDED = {
        "method": MetadataOfferingMethods.RDFA,
        "label": "Embedded OpenGraph",
        "acronym": "opengraph-html",
        "format": MetadataFormats.RDFA,
    }  # OpenGraph is based on RDFa
    SCHEMAORG_EMBEDDED = {
        "method": MetadataOfferingMethods.JSON_IN_HTML,
        "label": "Schema.org JSON-LD (Embedded)",
        "acronym": "schemaorg-html",
        "format": MetadataFormats.JSONLD,
    }
    RDFA_EMBEDDED = {
        "method": MetadataOfferingMethods.RDFA,
        "label": "Embedded RDFa",
        "acronym": "rdfa-html",
        "format": MetadataFormats.RDFA,
    }
    MICRODATA_EMBEDDED = {
        "method": MetadataOfferingMethods.MICRODATA,
        "label": "Embedded Microdata",
        "acronym": "microdata-html",
        "format": MetadataFormats.MICRODATA,
    }
    SCHEMAORG_NEGOTIATED = {
        "method": MetadataOfferingMethods.CONTENT_NEGOTIATION,
        "label": "Schema.org JSON-LD (Negotiated)",
        "acronym": "schemaorg-negotiated",
        "format": MetadataFormats.JSONLD,
    }
    DATACITE_JSON_NEGOTIATED = {
        "method": MetadataOfferingMethods.CONTENT_NEGOTIATION,
        "label": "Datacite Search",
        "acronym": "datacite-negotiated",
        "format": MetadataFormats.JSON,
    }
    CSL_JSON_NEGOTIATED = {
        "method": MetadataOfferingMethods.CONTENT_NEGOTIATION,
        "label": "CSL-JSON (Negotiated)",
        "acronym": "csl-negotiated",
        "format": MetadataFormats.JSON,
    }
    RDF_NEGOTIATED = {
        "method": MetadataOfferingMethods.CONTENT_NEGOTIATION,
        "label": "Linked Data (RDF)",
        "acronym": "rdf-negotiated",
        "format": MetadataFormats.RDF,
    }
    XML_NEGOTIATED = {
        "method": MetadataOfferingMethods.CONTENT_NEGOTIATION,
        "label": "Generic XML (Negotiated)",
        "acronym": "xml-negotiated",
        "format": MetadataFormats.XML,
    }
    XML_TYPED_LINKS = {
        "method": MetadataOfferingMethods.TYPED_LINKS,
        "label": "Generic XML, Typed Links",
        "acronym": "xml-type-linked",
        "format": MetadataFormats.XML,
    }
    RDF_TYPED_LINKS = {
        "method": MetadataOfferingMethods.TYPED_LINKS,
        "label": "Linked Data (RDF), Typed Links",
        "acronym": "rdf-type-linked",
        "format": MetadataFormats.RDF,
    }  # Links in header which lead to a RDF resource
    SCHEMAORG_TYPED_LINKS = {
        "method": MetadataOfferingMethods.TYPED_LINKS,
        "label": "Schema.org JSON-LD, Typed Links",
        "acronym": "schemaorg-type-linked",
        "format": MetadataFormats.JSONLD,
    }
    # values given by the links themselves (cite-as, item, license), not metadata documents linked by them
    SIGNPOSTING_LINKS = {
        "method": MetadataOfferingMethods.SIGNPOSTING,
        "label": "Signposting Typed Links",
        "acronym": "signposting-linked",
        "format": MetadataFormats.LINKS,
    }
    TYPED_LINKS = {
        "method": MetadataOfferingMethods.TYPED_LINKS,
        "label": "Typed Links (HTML head)",
        "acronym": "type-linked",
        "format": MetadataFormats.LINKS,
    }
    RDF_SIGNPOSTING_LINKS = {
        "method": MetadataOfferingMethods.SIGNPOSTING,
        "label": "Linked Data (RDF), Signposting Links",
        "acronym": "rdf-signposting-linked",
        "format": MetadataFormats.RDF,
    }
    XML_SIGNPOSTING_LINKS = {
        "method": MetadataOfferingMethods.SIGNPOSTING,
        "label": "Generic XML, Signposting Links",
        "acronym": "xml-signposting-linked",
        "format": MetadataFormats.XML,
    }
    XML_GUESSED = {"method": None, "label": "Guessed XML Link", "acronym": "xml-guessed", "format": MetadataFormats.XML}
    OAI_ORE = {"method": MetadataOfferingMethods.TYPED_LINKS, "label": "OAI-ORE", "format": MetadataFormats.XML}

    def acronym(self):
        return self.value.get("acronym")

    def format(self):
        return self.value.get("format")

    def method(self):
        return self.value.get("method")

    def label(self):
        return self.value.get("label")


# levels of evidence for a metadata standard, see MetaDataCollector.standard_evidence
EVIDENCE_DECLARED = "declared"
EVIDENCE_ROOT = "root"
EVIDENCE_SECONDARY = "secondary"


class MetaDataCollector:
    """
    A class to collect a metadata from different metadata sources.

    ...

    Attributes
    ----------
    metadata_mapping : Mapper, optional
    Sources : enum.Enum
        Enum class to enumerate metadata sources
    source_metadata : dict
        Metadata souce in a dictionary.
    metadata_mapping : metadata_mapper.Mapper
        Metadata mapping to metadata sources
    logger : logging.Logger
    namespaces : list
        List of namespace.
    response : ResponseData
        Response of the last request() of this collector, None if it did not request anything

    Methods
    -------
    getEnumSourceNames()
        Class method returning the source names.
    request(url, accept=None, metric_id="FsF-F2-01M", pref_mime_type=None)
        Retrieve url via RequestHelper, returns the response if successful.
    getNamespaces()
        Return the namespaces of the metadata.
    getNamespacesfromIRIs(meta_source)
        Return the Namespaces given the Internatiolized Resource Identifiers(IRIs)
    """

    metadata_mapping: Mapper | None

    def __init__(
        self,
        sourcemetadata: dict | None = None,
        mapping: metadata_mapper.Mapper | None = None,
        logger: logging.Logger | None = None,
    ):
        """
        Parameters
        ----------
        sourcemetadata : dict, optional
            Metadata souce in a dictionary, default is None
        mapping : metadata_mapper.Mapper, optional
            Metadata mapping to metadata sources, default is None
        logger : logging.Logger, optional
            Logger object, default is None
        """
        self.source_metadata = sourcemetadata
        self.metadata_mapping = mapping
        self.metadata_format = None
        self.logger = logger
        # response of the last request() made by this collector
        self.response = None
        # namespaces used in the declaration parts
        self.namespaces = []
        # evidence for metadata standards (FsF-R1.3-01M): [(uri, level)], level is one of
        # EVIDENCE_DECLARED (conformsTo, profile ...), EVIDENCE_ROOT (determines the document: root element,
        # JSON-LD context, type of the main entity) or EVIDENCE_SECONDARY (used within the document)
        self.standard_evidence = []
        # namespaces recognized in lonked URIs
        self.linked_namespaces = {}
        self._content_type = None
        self.uris = []
        self.auth_token_type = "Basic"
        self.auth_token = None
        self.accept_type = None

    @classmethod
    def getEnumSourceNames(cls) -> MetadataSources:
        return MetadataSources

    @classmethod
    def getEnumMethodNames(cls) -> MetadataOfferingMethods:
        return MetadataOfferingMethods

    def setAcceptType(self, type):
        self.accept_type = type

    @property
    def content_type(self):
        """Content type set by the collector (e.g. "text/html" for embedded metadata),
        otherwise the one of the response retrieved with request()."""
        if self._content_type is not None:
            return self._content_type
        if self.response is not None:
            return self.response.content_type
        return None

    @content_type.setter
    def content_type(self, value):
        self._content_type = value

    async def request(self, url, accept=None, metric_id="FsF-F2-01M", pref_mime_type=None):
        """Retrieve url via RequestHelper.

        accept: AcceptTypes member, default: self.accept_type of the collector
        pref_mime_type: mime type preferred in the Accept header, default: self.pref_mime_type if the collector has one
        Returns the response (ResponseData) if it was successful (status 200 with content), otherwise None.
        The response is kept in self.response in both cases. The content is returned as retrieved,
        parsing is up to the collector."""
        # imported here: request_helper itself imports from this module
        from fuji_server.helper.request_helper import AcceptTypes, RequestHelper, find_initiator

        # the collector method calling request() is the initiator in the route log, not request() itself
        initiator = find_initiator(skip=1)
        self.response = None
        if not url:
            self.logger.info(f"{metric_id} : No URL given to retrieve metadata from")
            return None
        request_helper = RequestHelper(url, self.logger)
        request_helper.setAcceptType(accept or self.accept_type or AcceptTypes.default)
        pref_mime_type = pref_mime_type or getattr(self, "pref_mime_type", None)
        if pref_mime_type:
            request_helper.addAcceptType(pref_mime_type)
        request_helper.setAuthToken(self.auth_token, self.auth_token_type)
        await request_helper.content_negotiate(metric_id, initiator=initiator)
        self.response = request_helper.response
        if self.response.status == 200 and self.response.content:
            # Content-Type: application/ld+json; profile="https://w3id.org/ro/crate/1.1" declares the standard
            self.add_standard_evidence(self.content_type_profiles(self.response.headers), EVIDENCE_DECLARED)
            return self.response
        self.logger.info(f"{metric_id} : No metadata received from -: {url}, status -: {self.response.status}")
        return None

    def parsing_content_type(self, metric_id="FsF-F2-01M"):
        """Content type to parse the last response as (lower case, without parameters).

        The declared type (Content-Type header) is used unless it is generic (application/xml, application/json,
        text/plain, none ...) or contradicts the content: then the type detected from the content is used
        (mime_helper.identify_content_types, e.g. RDF/XML sent as application/xml, an HTML error page sent as
        application/json). Without a usable detected type: response.content_type as before (header, else guessed
        from URL or content). None without response."""
        response = self.response
        if response is None:
            return None
        declared = getattr(response, "declared_content_type", None)
        detected = (getattr(response, "detected_content_types", None) or [None])[0]
        if detected and detected not in TYPES_WITHOUT_FAMILY:
            if declared in GENERIC_TYPES or is_content_type_conflict(declared, detected):
                if detected != declared:
                    self.logger.info(
                        f"{metric_id} : Content type declared by the server -: {declared}, "
                        f"content identified as -: {detected}, parsed as such -: {response.url}"
                    )
                return detected
        content_type = str(response.content_type or "").split(";", 1)[0].strip().lower()
        return content_type or None

    def getNamespaces(self):
        return self.namespaces

    @staticmethod
    def content_type_profiles(headers):
        """URIs of the profile parameter of the Content-Type header (RFC 6906, space separated)."""
        try:
            content_type = str(headers.get("Content-Type") or "") if headers is not None else ""
        except (AttributeError, TypeError):
            return []
        profiles = []
        for value in re.findall(r';\s*profile\s*=\s*(?:"([^"]*)"|([^;\s]+))', content_type, re.IGNORECASE):
            profiles.extend((value[0] or value[1]).split())
        return profiles

    def add_standard_evidence(self, uris, level):
        """Add namespace or schema URIs as evidence of the given level (no duplicates, first level wins)."""
        known = {u for u, _level in self.standard_evidence}
        for uri in uris if isinstance(uris, (list, tuple, set)) else [uris]:
            uri = str(uri).strip() if uri is not None else ""
            if uri and uri not in known:
                self.standard_evidence.append((uri, level))
                known.add(uri)

    def get_standard_evidence(self):
        return list(self.standard_evidence)

    def getLinkedNamespaces(self):
        return self.linked_namespaces

    def getContentType(self):
        return self.content_type

    @staticmethod
    def merge_linked_namespaces(target, linked_namespaces):
        """Adds linked namespaces to target. A namespace found as value once stays one ('as_value')."""
        for namespace, entry in linked_namespaces.items():
            if namespace not in target or (entry or {}).get("as_value"):
                target[namespace] = entry

    def setLinkedNamespaces(self, meta_source, as_value=True):
        """Return the Namespaces given the Internatiolized Resource Identifiers(IRIs)

        Parameters
        ----------
        meta_source:str or lst
        as_value: the IRIs are values of properties, not types, schema locations ...
        """
        found_namespaces = {}
        extractor = _get_url_extractor()
        found_urls = []
        lov_helper = LinkedVocabHelper(Preprocessor.get_linked_vocab_index())
        if meta_source is not None:
            if isinstance(meta_source, str):
                found_urls = set(extractor.gen_urls(str(meta_source)))
            elif isinstance(meta_source, list):
                found_urls = set(meta_source)
            for url in found_urls:
                if isinstance(url, str):
                    found_lov = lov_helper.get_linked_vocab_by_iri(url)
                    if found_lov:
                        found_namespaces[found_lov.get("namespace")] = {**found_lov, "as_value": as_value}
            self.merge_linked_namespaces(self.linked_namespaces, found_namespaces)

    def set_auth_token(self, authtoken, authtokentype):
        self.auth_token = authtoken
        self.auth_token_type = authtokentype

    IANA_MEDIA_TYPE_URL = re.compile(
        r"^https?://(www\.)?iana\.org/assignments/media-types/([\w.+-]+/[\w.+-]+)/?$", re.IGNORECASE
    )

    @classmethod
    def normalize_media_type(cls, value):
        """IANA media type URLs (https://www.iana.org/assignments/media-types/text/csv) -> 'text/csv'.
        Other values (also URLs of other registries) are returned unchanged."""
        value = str(value).strip()
        match = cls.IANA_MEDIA_TYPE_URL.match(value)
        return match.group(2) if match else value

    def exclude_null(self, dt):
        # each value is cleaned only once - calling exclude_null twice per level (as before)
        # doubled the work on every nesting level (2^depth)
        if isinstance(dt, dict):
            cleaned = {}
            for k, v in dt.items():
                if k == "coordinates" and isinstance(v, list):
                    # coordinates: order matters, 0.0 and repeated values are valid
                    cleaned[k] = v
                    continue
                if v:
                    cv = self.exclude_null(v)
                    if cv:
                        cleaned[k] = cv
            return cleaned
        elif isinstance(dt, list):
            cleaned = []
            for v in dt:
                if v:
                    cv = self.exclude_null(v)
                    if cv:
                        cleaned.append(cv)
            try:
                # remove duplicates, keep the order
                return list(dict.fromkeys(cleaned))
            except TypeError:  # unhashable items (dicts, lists)
                return cleaned
        elif isinstance(dt, str):
            return dt.strip()
        else:
            return dt
