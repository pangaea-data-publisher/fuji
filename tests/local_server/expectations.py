# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Ground truth: what each test page offers and which metadata it contains.

The expectations are derived from the source documents under ``web/``, NOT from what F-UJI
returns today. A failing test therefore means: F-UJI does not recognise a way of offering
metadata, or it reads a field incorrectly.

Structure:

* ``DOC_*``   - which fields a metadata document / embedding contains
* ``RECORDS`` - per record: which sources (MetadataSources), offering methods and formats
  F-UJI has to recognise, and which fields with which values it has to extract.

Rule: a field is only expected if the source document provides it unambiguously.
Where a format has no clear slot for a field (e.g. ``dc:rights`` in oai_dc can be a licence
or an access right), the field is not expected.

Placeholders: ``LANDING`` is replaced at runtime by the landing page URL, ``BASE`` by the
server base URL.
"""

from __future__ import annotations

LANDING = "{LANDING}"
BASE = "{BASE}"

TITLE = "F-UJI Test Dataset: Sea Surface Temperature Sample"
DESCRIPTION = "Synthetic sea surface temperature time series used as a stable fixture for F-UJI tests."
LICENSE = "https://creativecommons.org/licenses/by/4.0/"
KEYWORDS = {"sea surface temperature", "test data"}
PUBLISHER = "F-UJI Test Repository"
CREATOR = "Jane Doe"
DATE = "2024-01-03"
DATA_URL = LANDING + "data.csv"

# Values that belong to OTHER nodes (catalogue, sub-datasets, web page, neighbouring dataset)
# and must never end up in the result.
FOREIGN_VALUES = {
    "Related Dataset (should not win)",
    "Part 1: January subset",
    "Part 2: February subset",
    "https://creativecommons.org/publicdomain/zero/1.0/",
    "F-UJI Test Catalog",
    "Landing page",
}

# --------------------------------------------------------------------------- #
# Content of the source documents (field name = key in F-UJI's metadata_merged)
# --------------------------------------------------------------------------- #
_CORE = {
    "title": TITLE,
    "summary": DESCRIPTION,
    "creator": {CREATOR},
    "publisher": {PUBLISHER},
    "publication_date": DATE,
    "keywords": KEYWORDS,
    "object_identifier": LANDING,
}


def doc(*, without=(), **fields):
    d = {k: v for k, v in _CORE.items() if k not in without}
    d.update(fields)
    return d


# DataCite kernel-4: publicationYear 2024; rightsList: CC-BY + openAccess; no data link
DOC_DATACITE = doc(
    publication_date="2024",
    license=LICENSE,
    language="en",
    object_type="Dataset",
    access_level="info:eu-repo/semantics/openAccess",
    # relatedIdentifier/@relationType must arrive as relation_type
    related_resources={"https://github.com/pangaea-data-publisher/fuji": "IsDocumentedBy"},
    # formats/format and sizes/size describe the dataset as a whole (no data link in DataCite)
    object_format={"text/csv"},
    object_size="138",
)
# oai_dc: dc:rights is ambiguous (licence or access right) -> only access_level is checked
DOC_OAI_DC = doc(language="en", object_type="Dataset", access_level="info:eu-repo/semantics/openAccess")
# ISO 19139: licence via otherConstraints/Anchor, data link via onLine/linkage
DOC_ISO19139 = doc(license=LICENSE, language="en", object_type="Dataset", object_content_identifier={DATA_URL})
# DDI Codebook 2.5: stdyDscr/citation (title, AuthEnty, producer, prodDate, distDate, IDNo),
# dataKind, fileDscr/@URI. No licence expected: DDI 2.5 has no licence element, useStmt/conditions
# are general conditions of use.
DOC_DDI = doc(
    object_type="Dataset",
    object_content_identifier={DATA_URL},
    object_content_details={DATA_URL: {"type": "text/csv"}},  # fileDscr/fileTxt/fileType
)
# DCAT (Turtle and RDF/XML are identical)
DOC_DCAT = doc(
    license=LICENSE,
    language="en",
    object_type="Dataset",
    object_content_identifier={DATA_URL},
    # dcat:mediaType (IANA URL) / dcterms:format, dcat:byteSize
    object_content_details={DATA_URL: {"type": "text/csv", "size": "138"}},
    access_level="http://publications.europa.eu/resource/authority/access-right/PUBLIC",
)
DOC_DCAT_NO_SIZE = dict(DOC_DCAT, object_content_details={DATA_URL: {"type": "text/csv"}})
# _shared/schemaorg.jsonld (nested, with inLanguage)
# distribution: DataDownload with contentUrl, encodingFormat, contentSize
DOC_SCHEMAORG = doc(
    license=LICENSE,
    language="en",
    object_type="Dataset",
    object_content_identifier={DATA_URL},
    object_content_details={DATA_URL: {"type": "text/csv", "size": "138"}},
    access_free=True,
)
DOC_SCHEMAORG_NO_SIZE = dict(DOC_SCHEMAORG, object_content_details={DATA_URL: {"type": "text/csv"}})
# RO-Crate (ro-crate-metadata.json): root data entity "./" (not the metadata descriptor),
# File with encodingFormat/contentSize via hasPart
DOC_ROCRATE = doc(
    license=LICENSE,
    object_content_identifier={DATA_URL},
    object_content_details={DATA_URL: {"type": "text/csv", "size": "2048"}},
)
# embedded JSON-LD and all its variants (no inLanguage); DataDownload with contentUrl and encodingFormat
DOC_EMB_JSONLD = doc(
    license=LICENSE,
    object_type="Dataset",
    object_content_identifier={DATA_URL},
    object_content_details={DATA_URL: {"type": "text/csv"}},
    access_free=True,
)
# _shared/schemaorg-graph.jsonld: like the embedded JSON-LD, the DataDownload also has a contentSize
DOC_SCHEMAORG_GRAPH = dict(DOC_EMB_JSONLD, object_content_details={DATA_URL: {"type": "text/csv", "size": "138"}})
DOC_DC_META = doc(license=LICENSE, language="en", object_type="Dataset")
# Highwire: citation_abstract is the description, one citation_keywords tag per keyword.
# No identifier: the page has no citation_doi/citation_id; citation_public_url is a page URL.
DOC_HIGHWIRE = doc(without=("object_identifier",), language="en")
# Highwire article page: two citation_author tags, publisher-assigned citation_id, citation_pdf_url.
# citation_public_url / citation_abstract_html_url are page URLs, not identifiers or values.
DOC_HIGHWIRE_ARTICLE = doc(
    creator={"Jane Doe", "John Roe"},
    object_identifier="FUJI-TEST-ARTICLE-1",
    language="en",
    object_content_identifier={LANDING + "article.pdf"},
)
# OpenGraph: og:title, og:description, og:url (og:type=website, og:site_name is not a publisher)
DOC_OPENGRAPH = {"title": TITLE, "summary": DESCRIPTION, "object_identifier": LANDING}
DOC_RDFA = doc(
    license=LICENSE,
    object_type="Dataset",
    object_content_identifier={DATA_URL},
    object_content_details={DATA_URL: {"type": "text/csv"}},  # dcat:downloadURL + dcterms:format
)
# Microdata with repeated properties: two creators, repeated keywords, PropertyValue identifier,
# CreativeWork licence, two distributions, inLanguage
DOC_MICRODATA_LISTS = doc(
    creator={"Jane Doe", "John Roe"},
    license=LICENSE,
    language="en",
    object_type="Dataset",
    object_content_identifier={DATA_URL, LANDING + "data.json"},
    object_content_details={DATA_URL: {"type": "text/csv"}, LANDING + "data.json": {"type": "application/json"}},
)
DOC_MICRODATA = doc(
    license=LICENSE,
    object_type="Dataset",
    object_content_identifier={DATA_URL},
    object_content_details={DATA_URL: {"type": "text/csv"}},
)

# ---------------- further metadata standards, one per mapping in fuji_server/helper/metadata_mapper.py
# MODS 3.7: titleInfo, name/role marcrelator Author, originInfo/dateIssued, subject/topic, abstract,
# identifier[@type=uri], accessCondition[@type='use and reproduction']/@xlink:href, languageTerm,
# genre[@authority=datacite], location/url[@access='raw object']
DOC_MODS = doc(license=LICENSE, language="en", object_type="Dataset", object_content_identifier={DATA_URL})
# METS: the MODS record above in dmdSec plus fileSec/file (MIMETYPE) /FLocat with the same data file
DOC_METS = dict(DOC_MODS, object_content_details={DATA_URL: {"type": "text/csv"}})
# EML 2.2.0: creator/individualName, pubDate, abstract/para, keywordSet, licensed/url, distribution/online/url,
# publisher/organizationName, alternateIdentifier + packageId
# EML: three creators - a person (givenName + surName), a person with surName only (givenName is optional,
# surName mandatory) and an organisation (organizationName instead of individualName)
DOC_EML = doc(
    creator={"Jane Doe", "Roe", "F-UJI Test Consortium"},
    license=LICENSE,
    language="en",
    object_content_identifier={DATA_URL},
)
# CLARIN CMDI 1.2, OLAC-DcmiTerms profile; Header/MdSelfLink is the record's own link, ResourceProxy type Resource
# is the data file. MdCreator is the creator of the METADATA record, not of the dataset.
DOC_CMDI = doc(
    license=LICENSE,
    language="en",
    object_type="Dataset",
    object_content_identifier={DATA_URL},
    object_content_details={DATA_URL: {"type": "text/csv"}},  # ResourceType/@mimetype
)
# DDI Lifecycle 3.2: r:Citation (Title, Creator, Publisher, PublicationDate, Language, InternationalIdentifier),
# r:Abstract, TopicalCoverage/Keyword, KindOfData, pi:DataFileURI. No licence: r:Copyright is a copyright statement.
DOC_DDI3 = doc(language="en", object_type="Dataset", object_content_identifier={DATA_URL})
# DIF 10: Dataset_Citation, Science_Keywords (GCMD hierarchy) + Ancillary_Keyword, Use_Constraints/License_URL,
# Related_URL[GET DATA], Dataset_Language. No identifier: the record has no Persistent_Identifier
# (Online_Resource is the landing page link, not an identifier).
DOC_DIF = doc(
    without=("object_identifier",),
    keywords=KEYWORDS | {"EARTH SCIENCE", "OCEANS", "OCEAN TEMPERATURE", "SEA SURFACE TEMPERATURE"},
    license=LICENSE,
    language="en",
    object_content_identifier={DATA_URL},
)
# ISO 19115-3 (mdb/cit/mri): same content as the ISO 19139 record, in the 19115-3 encoding
DOC_ISO19115_3 = DOC_ISO19139
# EAD 2002: eadid, unittitle, origination/persname, publicationstmt/publisher, abstract, controlaccess/subject,
# userestrict, langusage, dao/@xlink:href. No publication date (unitdate is the date of the material)
# and no object type (archdesc/@level describes the level of description).
DOC_EAD = doc(
    without=("publication_date",),
    license=LICENSE,
    language="en",
    object_content_identifier={DATA_URL},
    object_content_details={DATA_URL: {"type": "text/csv"}},  # dao/@xlink:role
)
# TEI P5 header: titleStmt, publicationStmt (publisher, date, idno, availability/licence), profileDesc
# (abstract, langUsage, textClass/keywords/term). availability/@status="free".
DOC_TEI = doc(license=LICENSE, language="en", access_level="free")
# SPASE 2.8.0: ResourceHeader (ResourceName, Description, PublicationInfo: Authors, PublicationDate, PublishedBy),
# AccessInformation (AccessRights, RightsList/Rights with RightsURI, RightsName, RightsIdentifier, AccessURL),
# Keyword. No identifier: no DOI.
DOC_SPASE = doc(
    without=("object_identifier",),
    license=LICENSE,
    access_level="Open",
    object_content_identifier={DATA_URL},
    # AccessInformation/Format is a SPASE format name, kept as given
    object_content_details={DATA_URL: {"type": "CSV"}},
)
# SPASE 2.7.0: same content, but rights as lowercase rightsList/rights holding the licence title
# (schema documentation: "Use the complete title of a license"), so the expected licence value is the title.
DOC_SPASE_27 = dict(DOC_SPASE, license="Creative Commons Attribution 4.0 International")
# DataCite JSON as returned by DataCite content negotiation / REST API (DataCite "XML to JSON mapping",
# kernel-4.5: publisher is an object with publisher.name): identifiers, titles, creators, publisher,
# publicationYear, dates[Issued], subjects, rightsList, descriptions, language, types, plus the
# administrative fields id, url, contentUrl, providerId, clientId, agency, state
DOC_DATACITE_JSON = doc(
    license=LICENSE,
    language="en",
    object_type="Dataset",
    object_content_identifier={DATA_URL},
    object_format={"text/csv"},
    object_size="138",
)
# plain Dublin Core RDF (no DCAT, no schema.org) -> F-UJI's generic SPARQL mapping
DOC_DC_RDF = doc(license=LICENSE, language="en", object_type="Dataset")
# EPrints meta tags: eprints.title, creators_name, abstract, date, publisher, type, official_url/id_number.
# No keywords (free-text field) and no language (not a core EPrints field).
DOC_EPRINTS = doc(without=("keywords",), object_type="dataset")
# Full EPrints abstract page (modelled on a real ReShare page): eprints.* tags incl. repeated eprints.keywords,
# eprints.language, eprints.document_url, plus the DC.* tags EPrints' Export::DC writes. No licence: DC.rights
# carries EPrints' internal licence code (cc_by_4), not a licence URI.
DOC_EPRINTS_FULL = doc(language="en", object_type="Dataset", object_content_identifier={DATA_URL})

# What the signposting links themselves contribute (cite-as, item, license, type)
SIGNPOSTING_LINKS = {
    "object_identifier": LANDING,
    "object_content_identifier": {DATA_URL},
    "object_content_details": {DATA_URL: {"type": "text/csv"}},  # type attribute of the item link
    "license": LICENSE,
    "object_type": "Dataset",
}


def merge(*docs):
    out: dict = {}
    for d in docs:
        for k, v in d.items():
            if isinstance(v, set):
                out[k] = out.get(k, set()) | v
            else:
                out.setdefault(k, v)
    return out


# --------------------------------------------------------------------------- #
# Records
# --------------------------------------------------------------------------- #
# offered: set of (offering_method, format). A frozenset lists the accepted values where the
# classification is legitimately ambiguous (HTML vs. XHTML, OpenGraph as meta tag or RDFa).
HTML = frozenset({"html", "xhtml"})
JSONLD_OR_RDF = frozenset({"json-ld", "rdf"})

CN_XML = ("content_negotiation", "xml")
CN_RDF = ("content_negotiation", "rdf")
CN_JSONLD = ("content_negotiation", JSONLD_OR_RDF)
SP_XML = ("signposting", "xml")
SP_RDF = ("signposting", "rdf")
SP_JSONLD = ("signposting", JSONLD_OR_RDF)
EMB_JSONLD = ("json_in_html", "json-ld")

RECORDS: dict[str, dict] = {
    # ---------------- embedded
    "emb-none": {"sources": set(), "offered": set(), "fields": {}},
    "emb-jsonld": {"sources": {"SCHEMAORG_EMBEDDED"}, "offered": {EMB_JSONLD}, "fields": DOC_EMB_JSONLD},
    "emb-dc-meta": {"sources": {"DUBLINCORE_EMBEDDED"}, "offered": {("meta_tag", HTML)}, "fields": DOC_DC_META},
    "emb-highwire": {
        "sources": {"HIGHWIRE_EPRINTS_EMBEDDED"},
        "offered": {("meta_tag", HTML)},
        "fields": DOC_HIGHWIRE,
    },
    "emb-highwire-article": {
        "sources": {"HIGHWIRE_EPRINTS_EMBEDDED"},
        "offered": {("meta_tag", HTML)},
        "fields": DOC_HIGHWIRE_ARTICLE,
    },
    "emb-opengraph": {
        "sources": {"OPENGRAPH_EMBEDDED"},
        "offered": {(frozenset({"meta_tag", "rdfa"}), frozenset({"html", "xhtml", "rdfa"}))},
        "fields": DOC_OPENGRAPH,
    },
    "emb-rdfa": {"sources": {"RDFA_EMBEDDED"}, "offered": {("rdfa", "rdfa")}, "fields": DOC_RDFA},
    "emb-microdata": {
        "sources": {"MICRODATA_EMBEDDED"},
        "offered": {("microdata", "microdata")},
        "fields": DOC_MICRODATA,
    },
    "emb-eprints": {
        "sources": {"HIGHWIRE_EPRINTS_EMBEDDED"},
        "offered": {("meta_tag", HTML)},
        "fields": DOC_EPRINTS,
    },
    "emb-eprints-full": {
        "sources": {"HIGHWIRE_EPRINTS_EMBEDDED", "DUBLINCORE_EMBEDDED"},
        "offered": {("meta_tag", HTML)},
        "fields": DOC_EPRINTS_FULL,
    },
    "emb-microdata-lists": {
        "sources": {"MICRODATA_EMBEDDED"},
        "offered": {("microdata", "microdata")},
        "fields": DOC_MICRODATA_LISTS,
    },
    # ---------------- content negotiation
    "cn-406": {"sources": set(), "offered": set(), "fields": {}},
    "cn-datacite": {"sources": {"XML_NEGOTIATED"}, "offered": {CN_XML}, "fields": DOC_DATACITE},
    "cn-oai-dc": {"sources": {"XML_NEGOTIATED"}, "offered": {CN_XML}, "fields": DOC_OAI_DC},
    "cn-iso19139": {"sources": {"XML_NEGOTIATED"}, "offered": {CN_XML}, "fields": DOC_ISO19139},
    "cn-ddi": {"sources": {"XML_NEGOTIATED"}, "offered": {CN_XML}, "fields": DOC_DDI},
    "cn-dcat-ttl": {"sources": {"RDF_NEGOTIATED"}, "offered": {CN_RDF}, "fields": DOC_DCAT},
    "cn-dcat-rdfxml": {"sources": {"RDF_NEGOTIATED"}, "offered": {CN_RDF}, "fields": DOC_DCAT},
    "cn-schemaorg": {"sources": {"SCHEMAORG_NEGOTIATED"}, "offered": {CN_JSONLD}, "fields": DOC_SCHEMAORG},
    "cn-schemaorg-graph": {"sources": {"SCHEMAORG_NEGOTIATED"}, "offered": {CN_JSONLD}, "fields": DOC_SCHEMAORG_GRAPH},
    "cn-mods": {"sources": {"XML_NEGOTIATED"}, "offered": {CN_XML}, "fields": DOC_MODS},
    "cn-mets": {"sources": {"XML_NEGOTIATED"}, "offered": {CN_XML}, "fields": DOC_METS},
    "cn-eml": {"sources": {"XML_NEGOTIATED"}, "offered": {CN_XML}, "fields": DOC_EML},
    "cn-cmdi": {"sources": {"XML_NEGOTIATED"}, "offered": {CN_XML}, "fields": DOC_CMDI},
    "cn-ddi3": {"sources": {"XML_NEGOTIATED"}, "offered": {CN_XML}, "fields": DOC_DDI3},
    "cn-dif": {"sources": {"XML_NEGOTIATED"}, "offered": {CN_XML}, "fields": DOC_DIF},
    "cn-iso19115-3": {"sources": {"XML_NEGOTIATED"}, "offered": {CN_XML}, "fields": DOC_ISO19115_3},
    "cn-ead": {"sources": {"XML_NEGOTIATED"}, "offered": {CN_XML}, "fields": DOC_EAD},
    "cn-tei": {"sources": {"XML_NEGOTIATED"}, "offered": {CN_XML}, "fields": DOC_TEI},
    "cn-spase": {"sources": {"XML_NEGOTIATED"}, "offered": {CN_XML}, "fields": DOC_SPASE},
    "cn-spase-27": {"sources": {"XML_NEGOTIATED"}, "offered": {CN_XML}, "fields": DOC_SPASE_27},
    "cn-datacite-json": {
        "sources": {"DATACITE_JSON_NEGOTIATED"},
        "offered": {("content_negotiation", frozenset({"json", "json-ld"}))},
        "fields": DOC_DATACITE_JSON,
    },
    "cn-datacite-json-43": {
        "sources": {"DATACITE_JSON_NEGOTIATED"},
        "offered": {("content_negotiation", frozenset({"json", "json-ld"}))},
        "fields": DOC_DATACITE_JSON,
    },
    "cn-datacite-json-42": {
        "sources": {"DATACITE_JSON_NEGOTIATED"},
        "offered": {("content_negotiation", frozenset({"json", "json-ld"}))},
        "fields": DOC_DATACITE_JSON,
    },
    "cn-dc-rdf": {"sources": {"RDF_NEGOTIATED"}, "offered": {CN_RDF}, "fields": DOC_DC_RDF},
    # ---------------- signposting (HTTP Link header)
    "sp-landing-only": {
        "sources": set(),
        "offered": set(),
        "fields": {k: v for k, v in SIGNPOSTING_LINKS.items() if k != "object_type"},
    },
    "sp-datacite": {
        "sources": {"XML_SIGNPOSTING_LINKS"},
        "offered": {SP_XML},
        "fields": merge(DOC_DATACITE, SIGNPOSTING_LINKS),
    },
    # signposting is read for every landing page, also for non HTML ones
    "sp-nonhtml-landing": {
        "sources": {"XML_SIGNPOSTING_LINKS"},
        "offered": {SP_XML},
        "fields": merge(DOC_DATACITE, SIGNPOSTING_LINKS),
    },
    "sp-oai-dc": {
        "sources": {"XML_SIGNPOSTING_LINKS"},
        "offered": {SP_XML},
        "fields": merge(DOC_OAI_DC, SIGNPOSTING_LINKS),
    },
    "sp-iso19139": {
        "sources": {"XML_SIGNPOSTING_LINKS"},
        "offered": {SP_XML},
        "fields": merge(DOC_ISO19139, SIGNPOSTING_LINKS),
    },
    "sp-ddi": {"sources": {"XML_SIGNPOSTING_LINKS"}, "offered": {SP_XML}, "fields": merge(DOC_DDI, SIGNPOSTING_LINKS)},
    "sp-dcat-ttl": {
        "sources": {"RDF_SIGNPOSTING_LINKS"},
        "offered": {SP_RDF},
        "fields": merge(DOC_DCAT, SIGNPOSTING_LINKS),
    },
    "sp-dcat-rdfxml": {
        "sources": {"RDF_SIGNPOSTING_LINKS"},
        "offered": {SP_RDF},
        "fields": merge(DOC_DCAT, SIGNPOSTING_LINKS),
    },
    "sp-schemaorg": {
        "sources": {"RDF_SIGNPOSTING_LINKS"},
        "offered": {SP_JSONLD},
        "fields": merge(DOC_SCHEMAORG, SIGNPOSTING_LINKS),
    },
    "sp-schemaorg-graph": {
        "sources": {"RDF_SIGNPOSTING_LINKS"},
        "offered": {SP_JSONLD},
        "fields": merge(DOC_SCHEMAORG_GRAPH, {"object_identifier": LANDING}),
    },
    # linkset: DataCite + DCAT, plus cite-as/item/license/type
    "sp-linkset": {
        "sources": {"XML_SIGNPOSTING_LINKS", "RDF_SIGNPOSTING_LINKS"},
        "offered": {SP_XML, SP_RDF},
        "fields": merge(DOC_DATACITE, DOC_DCAT, SIGNPOSTING_LINKS),
    },
    # RO-Crate via describedby with profile="https://w3id.org/ro/crate"
    "sp-rocrate": {"sources": {"RDF_SIGNPOSTING_LINKS"}, "offered": {SP_JSONLD}, "fields": DOC_ROCRATE},
    # ---------------- links in the HTML head
    "html-describedby-ttl": {
        "sources": {"RDF_SIGNPOSTING_LINKS"},
        "offered": {SP_RDF},
        "fields": merge(DOC_DCAT, {"object_identifier": LANDING, "object_content_identifier": {DATA_URL}}),
    },
    "html-describedby-xml": {
        "sources": {"XML_SIGNPOSTING_LINKS"},
        "offered": {SP_XML},
        "fields": merge(DOC_DATACITE, {"object_identifier": LANDING, "object_content_identifier": {DATA_URL}}),
    },
    "html-alternate-ttl": {"sources": {"RDF_TYPED_LINKS"}, "offered": {("typed_links", "rdf")}, "fields": DOC_DCAT},
    # ---------------- everything combined: recognition only (values come from several sources)
    "full": {
        "sources": {
            "SCHEMAORG_EMBEDDED",
            "XML_NEGOTIATED",
            "RDF_NEGOTIATED",
            "SCHEMAORG_NEGOTIATED",
            "XML_SIGNPOSTING_LINKS",
            "RDF_SIGNPOSTING_LINKS",
        },
        "offered": {EMB_JSONLD, CN_XML, CN_RDF, CN_JSONLD, SP_XML, SP_RDF},
        "fields": None,
    },
    # ---------------- PID resolver: start at the PID, metadata on the target landing page
    "pid-fuji-test": {
        "sources": {"SCHEMAORG_EMBEDDED"},
        "offered": {EMB_JSONLD},
        "landing": BASE + "/emb-jsonld-pid-id/",
        "fields": merge(
            {
                k: v
                for k, v in DOC_EMB_JSONLD.items()
                if k not in ("object_identifier", "object_content_identifier", "object_content_details")
            },
            {
                "object_identifier": BASE + "/pid-fuji-test/",
                "object_content_identifier": {BASE + "/emb-jsonld-pid-id/data.csv"},
                "object_content_details": {BASE + "/emb-jsonld-pid-id/data.csv": {"type": "text/csv"}},
            },
        ),
    },
}

# How F-UJI classifies the response to the landing page URL (LandingPageState)
RECORDS.update(
    {
        # 410: the tombstone page is read (embedded metadata, Link header), but not counted as accessible
        "lp-tombstone": {
            "sources": {"SCHEMAORG_EMBEDDED", "SIGNPOSTING_LINKS"},
            "offered": {EMB_JSONLD, ("signposting", "links")},
            "fields": DOC_EMB_JSONLD,
            "landing_state": "tombstone",
            "landing_accessible": False,
        },
        # 401-403 and 202: no landing page, nothing is read from the response (also not its Link header)
        "lp-forbidden": {
            "fields": {},
            "sources": set(),
            "offered": set(),
            "landing_state": "auth_required",
            "landing_accessible": False,
        },
        "lp-accepted": {
            "fields": {},
            "sources": set(),
            "offered": set(),
            "landing_state": "not_delivered",
            "landing_accessible": False,
        },
    }
)
RECORDS["emb-jsonld"]["landing_state"] = "accessible"
RECORDS["emb-jsonld"]["landing_accessible"] = True

# The values of the links themselves (cite-as, item, license) are a metadata source of their own:
# SIGNPOSTING_LINKS for the Link header / linkset, TYPED_LINKS for <link> elements in the HTML head.
SP_LINKS = ("signposting", "links")
TL_LINKS = ("typed_links", "links")
for _record in (
    "full",
    "sp-landing-only",
    "sp-datacite",
    "sp-nonhtml-landing",
    "sp-oai-dc",
    "sp-iso19139",
    "sp-ddi",
    "sp-dcat-ttl",
    "sp-dcat-rdfxml",
    "sp-schemaorg",
    "sp-schemaorg-graph",
    "sp-linkset",
    "sp-rocrate",
):
    RECORDS[_record]["sources"] = RECORDS[_record]["sources"] | {"SIGNPOSTING_LINKS"}
    RECORDS[_record]["offered"] = RECORDS[_record]["offered"] | {SP_LINKS}
for _record in ("html-describedby-ttl", "html-describedby-xml"):
    RECORDS[_record]["sources"] = RECORDS[_record]["sources"] | {"TYPED_LINKS"}
    RECORDS[_record]["offered"] = RECORDS[_record]["offered"] | {TL_LINKS}

# ---------------- schema.org JSON-LD: syntactic variants of the same dataset
JSONLD_VARIANTS = [
    "emb-jsonld-graph",
    "emb-jsonld-graph-webpage",
    "emb-jsonld-mainentity",
    "emb-jsonld-about",
    "emb-jsonld-array",
    "emb-jsonld-array-noise-first",
    "emb-jsonld-multi-script",
    "emb-jsonld-multi-script-noise-first",
    "emb-jsonld-http-context",
    "emb-jsonld-context-object",
    "emb-jsonld-context-array",
    "emb-jsonld-prefixed",
    "emb-jsonld-expanded",
    "emb-jsonld-type-array",
    "emb-jsonld-catalog",
    "emb-jsonld-included-in-catalog",
    "emb-jsonld-reverse",
    "emb-jsonld-identifier-propertyvalue",
    "emb-jsonld-haspart",
    "emb-jsonld-two-datasets-related-first",
    "emb-jsonld-no-id",
    "emb-jsonld-cdata",
    "emb-jsonld-creator-list",
    "emb-jsonld-pid-id",
]
for _name in JSONLD_VARIANTS:
    RECORDS[_name] = {"sources": {"SCHEMAORG_EMBEDDED"}, "offered": {EMB_JSONLD}, "fields": dict(DOC_EMB_JSONLD)}

# ---------------- Croissant 1.0 (schema.org extension for ML datasets, mlcommons.org), embedded JSON-LD
RECORDS["emb-croissant"] = {
    "sources": {"SCHEMAORG_EMBEDDED"},
    "offered": {EMB_JSONLD},
    "fields": doc(
        license=LICENSE,
        object_type="Dataset",
        # cr:FileObject: files with contentUrl; the cr:FileSet (files inside the archive, matched by a glob)
        # has no URL of its own and is no data link
        object_content_identifier={LANDING + "data.zip", DATA_URL},
        object_content_details={
            LANDING + "data.zip": {"type": "application/zip", "size": "2048"},
            DATA_URL: {"type": "text/csv", "size": "138"},
        },
        # encodingFormat of the FileSet: format of the files in the archive
        object_format={"application/json"},
        # recordSet/field/name
        measured_variable={"time", "sea_surface_temperature"},
    ),
}

# ---------------- CSL-JSON (citeproc JSON) via content negotiation, as doi.org returns it for every DOI
CN_CSL = ("content_negotiation", "json")
RECORDS.update(
    {
        # DataCite flavour: categories, copyright (rights statement as text), URL = landing page
        "cn-csl-datacite": {
            "sources": {"CSL_JSON_NEGOTIATED"},
            "offered": {CN_CSL},
            "fields": doc(
                object_identifier=(LANDING, "https://doi.org/10.5072/fuji-test.csl"),
                language="en",
                object_type="Dataset",
                license="Creative Commons Attribution 4.0 International",
            ),
        },
        # Crossref flavour: subject, license list, JATS abstract, link list (data link with type; the
        # similarity-checking copy is no data link), resource.primary.URL = landing page
        "cn-csl-crossref": {
            "sources": {"CSL_JSON_NEGOTIATED"},
            "offered": {CN_CSL},
            "fields": doc(
                object_identifier=(LANDING, "https://doi.org/10.5555/fuji-test.crossref"),
                language="en",
                object_type="Dataset",
                license=LICENSE,
                object_content_identifier={DATA_URL},
                object_content_details={DATA_URL: {"type": "text/csv"}},
            ),
        },
    }
)

# ---------------- envelopes: a known format wrapped in a protocol or packaging format (content negotiation)
RECORDS.update(
    {
        "env-oai-pmh-oai-dc": {"sources": {"XML_NEGOTIATED"}, "offered": {CN_XML}, "fields": DOC_OAI_DC},
        "env-oai-pmh-datacite": {"sources": {"XML_NEGOTIATED"}, "offered": {CN_XML}, "fields": DOC_DATACITE},
        "env-oai-datacite": {"sources": {"XML_NEGOTIATED"}, "offered": {CN_XML}, "fields": DOC_DATACITE},
        "env-oai-pmh-oai-datacite": {"sources": {"XML_NEGOTIATED"}, "offered": {CN_XML}, "fields": DOC_DATACITE},
        "env-csw-iso19139": {"sources": {"XML_NEGOTIATED"}, "offered": {CN_XML}, "fields": DOC_ISO19139},
        "env-didl-mods": {"sources": {"XML_NEGOTIATED"}, "offered": {CN_XML}, "fields": DOC_MODS},
    }
)

# ---------------- data links: type, size and format of the data files as given in the metadata
RECORDS.update(
    {
        # accessURL is the landing page (DCAT-AP), downloadURL the file: only the file is a data link
        "dl-dcat-access-download": {
            "sources": {"RDF_NEGOTIATED"},
            "offered": {CN_RDF},
            "fields": {
                "title": TITLE,
                "object_content_identifier": {DATA_URL},
                "object_content_details": {DATA_URL: {"type": "text/csv", "size": "138"}},
            },
        },
        # the same file in two sources: type from the embedded JSON-LD, size from the DCAT document
        "dl-two-sources": {
            "sources": {"SCHEMAORG_EMBEDDED", "RDF_NEGOTIATED"},
            "offered": {EMB_JSONLD, CN_RDF},
            "fields": {
                "title": TITLE,
                "object_content_identifier": {DATA_URL},
                "object_content_details": {DATA_URL: {"type": "text/csv", "size": "138"}},
            },
        },
        # encodingFormat of the Dataset itself (plain MIME type and IANA media type URL)
        "dl-dataset-encodingformat": {
            "sources": {"SCHEMAORG_EMBEDDED"},
            "offered": {EMB_JSONLD},
            "fields": {
                "title": TITLE,
                "object_content_identifier": {DATA_URL},
                "object_format": {"text/csv", "application/x-netcdf"},
            },
        },
    }
)
# ---------------- metadata standards declared explicitly (profile), the documents are plain schema.org
RECORDS.update(
    {
        # Content-Type: application/ld+json; profile="https://w3id.org/ro/crate/1.1"
        "std-profile-content-type": {
            "sources": {"SCHEMAORG_NEGOTIATED"},
            "offered": {CN_JSONLD},
            "fields": DOC_SCHEMAORG,
        },
        # Link: <schemaorg.jsonld>; rel="describedby"; profile="https://w3id.org/ro/crate/1.1"
        "std-profile-link": {"sources": {"RDF_SIGNPOSTING_LINKS"}, "offered": {SP_JSONLD}, "fields": DOC_SCHEMAORG},
        # Link: <http://mlcommons.org/croissant/1.0>; rel="profile" (no other link values: no metadata source)
        "std-rel-profile": {
            "sources": {"SCHEMAORG_EMBEDDED"},
            "offered": {EMB_JSONLD, SP_LINKS},
            "fields": DOC_EMB_JSONLD,
        },
    }
)
RECORDS["emb-jsonld-creator-list"]["fields"]["creator"] = {"Jane Doe", "John Roe"}
RECORDS["emb-jsonld-pid-id"]["fields"]["object_identifier"] = BASE + "/pid-fuji-test/"
del RECORDS["emb-jsonld-expanded"]["fields"]["access_free"]  # the expanded page has no isAccessibleForFree


# ---------------- metadata schema F-UJI has to identify (namespace, substring of the reported schema)
SCHEMAS = {
    "cn-datacite": "http://datacite.org/schema/kernel-4",
    "sp-datacite": "http://datacite.org/schema/kernel-4",
    "sp-nonhtml-landing": "http://datacite.org/schema/kernel-4",
    "cn-oai-dc": "http://www.openarchives.org/OAI/2.0/oai_dc/",
    "cn-iso19139": "http://www.isotc211.org/2005/gmd",
    "cn-iso19115-3": "http://standards.iso.org/iso/19115/-3/mdb/",
    "cn-ddi": "ddi:codebook:2_5",
    "cn-ddi3": frozenset({"ddi:instance:3_2", "ddi:studyunit:3_2"}),
    "cn-mods": "http://www.loc.gov/mods/v3",
    "cn-mets": frozenset({"http://www.loc.gov/METS/", "http://www.loc.gov/mods/v3"}),
    "cn-eml": "https://eml.ecoinformatics.org/eml-2.2.0",
    "cn-cmdi": "http://www.clarin.eu/cmd/1",
    "cn-dif": "http://gcmd.gsfc.nasa.gov/Aboutus/xml/dif/",
    "cn-ead": "urn:isbn:1-931666-22-9",
    "cn-tei": "http://www.tei-c.org/ns/1.0",
    "cn-spase": "http://www.spase-group.org/data/schema",
    "cn-spase-27": "http://www.spase-group.org/data/schema",
    "cn-datacite-json": "http://datacite.org/schema/",
    "cn-datacite-json-43": "http://datacite.org/schema/",
    "cn-datacite-json-42": "http://datacite.org/schema/",
    "cn-dcat-ttl": "http://www.w3.org/ns/dcat#",
    "cn-dcat-rdfxml": "http://www.w3.org/ns/dcat#",
}


# --------------------------------------------------------------------------- #
# Metadata standards F-UJI must identify (FsF-R1.3-01M, from the namespaces it found), with the names of
# fuji_server/data/metadata_standards.yaml. A tuple means: one of these names.
# NOT_STANDARDS: standards that must NOT be reported (false positives of the URI matching).
# --------------------------------------------------------------------------- #
STD_DATACITE = "DataCite Metadata Schema"
STD_DC = ("Dublin Core", "Open Archive Initiative Dublin Core (OAI DC)")
STD_ISO = "ISO 19115"
STD_DDI = "DDI (Data Documentation Initiative)"
STD_MODS = "MODS (Metadata Object Description Schema)"
STD_DCAT = "DCAT (Data Catalog Vocabulary)"
STD_SCHEMAORG = "Schema.org"
STD_HIGHWIRE = "Highwire Meta Tags"
STD_EPRINTS_META = "EPrints Meta Tags"
STD_CSL = "Citation Style Language JSON Schema"
STD_ROCRATE = "RO-Crate"

STANDARDS: dict[str, set] = {
    **{
        r: {STD_DATACITE}
        for r in (
            "cn-datacite",
            "cn-datacite-json",
            "cn-datacite-json-42",
            "cn-datacite-json-43",
            "sp-datacite",
            "html-describedby-xml",
            "env-oai-datacite",
            "env-oai-pmh-datacite",
            "env-oai-pmh-oai-datacite",
        )
    },
    **{r: {STD_DC} for r in ("cn-oai-dc", "sp-oai-dc", "env-oai-pmh-oai-dc", "emb-dc-meta", "cn-dc-rdf")},
    **{r: {STD_ISO} for r in ("cn-iso19139", "cn-iso19115-3", "sp-iso19139", "env-csw-iso19139")},
    # root element gmi:MI_Metadata, with gmd inside: both standards
    "iss210-iso19115-2": {STD_ISO, "ISO 19115-2 - Imagery and gridded data"},
    **{r: {STD_DDI} for r in ("cn-ddi", "cn-ddi3", "sp-ddi")},
    "cn-mods": {STD_MODS},
    "cn-mets": {"METS - Metadata Encoding and Transmission Standard", STD_MODS},
    "env-didl-mods": {STD_MODS},
    "cn-eml": {"EML (Ecological Metadata Language)"},
    "cn-cmdi": {"Component MetaData Specification (CMDI)"},
    "cn-dif": {"DIF (Directory Interchange Format)"},
    "cn-ead": {"EAD (Encoded Archival Description)"},
    "cn-tei": {"TEI (Text Encoding Initiative) Guidelines"},
    "cn-spase": {"SPASE Data Model"},
    "cn-spase-27": {"SPASE Data Model"},
    **{
        r: {STD_DCAT}
        for r in (
            "cn-dcat-ttl",
            "cn-dcat-rdfxml",
            "sp-dcat-ttl",
            "sp-dcat-rdfxml",
            "html-alternate-ttl",
            "html-describedby-ttl",
            "dl-dcat-access-download",
            "emb-rdfa",
        )
    },
    **{
        r: {STD_SCHEMAORG}
        for r in (
            "cn-schemaorg",
            "cn-schemaorg-graph",
            "sp-schemaorg",
            "sp-schemaorg-graph",
            "emb-jsonld",
            "emb-microdata",
            "emb-microdata-lists",
            "pid-fuji-test",
            "dl-dataset-encodingformat",
        )
    },
    "dl-two-sources": {STD_SCHEMAORG, STD_DCAT},
    "emb-croissant": {"Croissant Format Specification", STD_SCHEMAORG},
    # declared only (profile parameter, profile attribute, rel=profile), the documents are plain schema.org
    "std-profile-content-type": {STD_ROCRATE, STD_SCHEMAORG},
    "std-profile-link": {STD_ROCRATE, STD_SCHEMAORG},
    "std-rel-profile": {"Croissant Format Specification", STD_SCHEMAORG},
    "emb-opengraph": {"The Open Graph protocol metadata format"},
    **{r: {STD_HIGHWIRE} for r in ("emb-highwire", "emb-highwire-article")},
    **{r: {STD_EPRINTS_META} for r in ("emb-eprints", "emb-eprints-full")},
    **{r: {STD_CSL} for r in ("cn-csl-datacite", "cn-csl-crossref")},
    # RO-Crate: conformsTo of the metadata descriptor (ro-crate-metadata.json), not of the dataset
    **{
        r: {STD_ROCRATE}
        for r in ("sp-rocrate", "iss329-rocrate-as-json", "iss542-rocrate-describedby", "iss542-rocrate-text-plain")
    },
}
# Envelopes are no metadata standard of the record they carry.
NOT_STANDARDS: dict[str, set] = {
    **{r: {"OAI-RDF Schema"} for r in ("env-oai-pmh-oai-dc", "env-oai-pmh-datacite", "env-oai-pmh-oai-datacite")},
    "env-csw-iso19139": {"Catalogue Service for the Web"},
    "env-didl-mods": {"Digital Item Declaration Language (DIDL)"},
    # meta tags are not the EPrints XML export format
    **{r: {"EPrints XML"} for r in ("emb-eprints", "emb-eprints-full")},
    # namespaces only used within a document (secondary evidence) are not counted by default
    # (server.ini metadata_standards_secondary_evidence = false), see SECONDARY_STANDARDS
    **{r: {"Dublin Core"} for r in ("cn-dcat-ttl", "cn-dcat-rdfxml", "sp-dcat-ttl", "emb-rdfa", "sp-rocrate")},
    "iss538-iso19139-coverage": {"Geography Markup Language"},
    "iss452-prov-in-jsonld": {"PROV"},
}

# found only with metadata_standards_secondary_evidence = true
SECONDARY_STANDARDS: dict[str, set] = {
    **{r: {"Dublin Core"} for r in ("cn-dcat-ttl", "cn-dcat-rdfxml", "sp-dcat-ttl", "emb-rdfa", "sp-rocrate")},
    "iss538-iso19139-coverage": {"Geography Markup Language"},
    "iss452-prov-in-jsonld": {"PROV"},
}


def resolve(value, landing: str, base: str):
    """Replace placeholders in (nested) expected values."""
    if isinstance(value, str):
        return value.replace(LANDING, landing).replace(BASE, base)
    if isinstance(value, (set, frozenset)):
        return {resolve(v, landing, base) for v in value}
    if isinstance(value, tuple):
        return tuple(resolve(v, landing, base) for v in value)
    if isinstance(value, list):
        return [resolve(v, landing, base) for v in value]
    if isinstance(value, dict):
        return {resolve(k, landing, base): resolve(v, landing, base) for k, v in value.items()}
    return value
