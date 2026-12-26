# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Records derived from F-UJI GitHub issues (https://github.com/pangaea-data-publisher/fuji/issues).

Each record reproduces HOW the metadata was presented in the issue (format, serialisation,
property, link type, Content-Type) and checks WHICH metadata F-UJI has to recognise from it.
The record directories are named ``iss<number>-<topic>``; the ``_record.json`` of each record
describes the presentation. Open issues are marked; their tests are expected to fail until the
issue is resolved.

Only fields that the issue is about are checked (plus the title where it shows that the document
was read at all). ``sources`` / ``offered`` are only given where the classification is part of
the issue or unambiguous.
"""

from __future__ import annotations

from .expectations import (
    BASE,
    CN_JSONLD,
    CN_RDF,
    CN_XML,
    CREATOR,
    DATA_URL,
    DATE,
    DESCRIPTION,
    DOC_DATACITE,
    DOC_DCAT,
    DOC_DCAT_NO_SIZE,
    DOC_EML,
    DOC_ISO19139,
    DOC_ROCRATE,
    DOC_SCHEMAORG,
    DOC_SCHEMAORG_NO_SIZE,
    EMB_JSONLD,
    JSONLD_OR_RDF,
    LANDING,
    LICENSE,
    PUBLISHER,
    SP_XML,
    TITLE,
    doc,
)

EMBEDDED = {"sources": {"SCHEMAORG_EMBEDDED"}, "offered": {EMB_JSONLD}}

# spatial / temporal coverage used in all coverage records (#537, #538)
BBOX = (7.0, 53.5, 9.5, 55.0)  # west, south, east, north (GeoJSON order)
PLACE = "German Bight"
COVERAGE = {
    "title": TITLE,
    "coverage_spatial": {"coordinates": BBOX, "name": PLACE},
    "coverage_temporal": {"start": "2023-01-01", "end": "2023-12-31"},
}

# Values of other nodes in the issue records that must never become dataset metadata
FOREIGN_VALUES = {
    "SAMPLE DATASET",
    "F-UJI Test Organisation",
    "Web page of the F-UJI test repository",
    "Data descriptor for the F-UJI test dataset",
    "Paper using the F-UJI test dataset",
    "Paper cited by the F-UJI test dataset",
    "Sea surface temperature table",
}

ISSUE_RECORDS: dict[str, dict] = {
    # ---------------- #610: Content-Type with charset parameter (regression since 4.0.0)
    "iss610-typedlink-iso-charset": {
        "issues": [610],
        "sources": {"XML_SIGNPOSTING_LINKS"},
        "offered": {SP_XML},
        "fields": DOC_ISO19139,
    },
    "iss610-cn-xml-charset": {
        "issues": [610],
        "sources": {"XML_NEGOTIATED"},
        "offered": {CN_XML},
        "fields": DOC_DATACITE,
    },
    "iss610-cn-jsonld-charset": {
        "issues": [610],
        "sources": {"SCHEMAORG_NEGOTIATED"},
        "offered": {CN_JSONLD},
        "fields": DOC_SCHEMAORG,
    },
    "iss610-cn-turtle-charset": {
        "issues": [610],
        "sources": {"RDF_NEGOTIATED"},
        "offered": {CN_RDF},
        "fields": DOC_DCAT,
    },
    # ---------------- linked JSON-LD with problematic URLs / Content-Types
    # own schema.org documents without contentSize
    "iss544-describedby-octet-stream": {"issues": [544], "fields": DOC_SCHEMAORG_NO_SIZE},
    "iss402-describedby-query": {"issues": [402], "fields": DOC_SCHEMAORG_NO_SIZE},
    "iss113-linkheader-alternate-query": {"issues": [113], "fields": DOC_SCHEMAORG},
    "iss507-embedded-and-describedby": {
        "issues": [507],
        # both ways of offering must be recognised
        "offered": {EMB_JSONLD, (frozenset({"typed_links", "signposting"}), JSONLD_OR_RDF)},
        "fields": doc(license=LICENSE, object_type="Dataset", object_content_identifier={DATA_URL}),
    },
    # ---------------- RO-Crate
    "iss329-rocrate-as-json": {"issues": [329, 325, 542], "fields": DOC_ROCRATE},
    "iss542-rocrate-describedby": {"issues": [542, 325], "fields": DOC_ROCRATE},
    "iss542-rocrate-text-plain": {"issues": [542], "fields": DOC_ROCRATE},
    # ---------------- schema.org presentations
    "iss595-mimetype-urls": {
        "issues": [595],
        **EMBEDDED,
        "fields": {
            "title": TITLE,
            # only IANA media type URLs are normalised; mime-type.com URLs are kept as given
            "object_format": {"https://mime-type.com/application/x-cdf/", "https://mime-type.com/application/csv"},
            # the EntryPoint URL is the data access point; blank node ids must not appear as data links
            "object_content_identifier": {"ftps://ftp.example.org/fuji-test/data/"},
            "object_content_details": {
                "ftps://ftp.example.org/fuji-test/data/": {"type": "https://mime-type.com/application/x-cdf/"}
            },
        },
    },
    "iss556-related-isbasedon-citation": {
        "issues": [556, 443],
        **EMBEDDED,
        "fields": {
            "title": TITLE,
            "related_resources": {
                "https://sample.org/": "isBasedOn",
                "https://doi.org/10.1234/fuji-test-paper": "citation",
            },
        },
    },
    "iss308-headline": {"issues": [308], **EMBEDDED, "fields": {"title": TITLE, "object_type": "Article"}},
    "iss279-sameas-handle": {
        "issues": [279, 294],
        **EMBEDDED,
        "fields": {"title": TITLE, "object_identifier": "https://hdl.handle.net/21.T11998/fuji-test"},
    },
    "iss449-datadownload-url": {
        "issues": [449],
        **EMBEDDED,
        "fields": {"title": TITLE, "object_content_identifier": {DATA_URL}},
    },
    "iss322-contentsize-units-iana-type": {
        "issues": [322, 225],
        **EMBEDDED,
        "fields": {"title": TITLE, "object_content_details": {DATA_URL: {"type": "text/csv", "size": "458746"}}},
    },
    "iss248-creator-name-variants": {
        "issues": [248],
        **EMBEDDED,
        "fields": {"title": TITLE, "creator": {"Jane Doe", "John Roe"}},
    },
    "iss304-context-redeclared-in-graph": {
        "issues": [304],
        **EMBEDDED,
        "fields": doc(license=LICENSE, object_type="Dataset"),
    },
    "iss313-organization-only": {"issues": [313, 256], "fields": {}},
    "iss452-prov-in-jsonld": {
        "issues": [452, 602],
        **EMBEDDED,
        "namespaces": {"http://www.w3.org/ns/prov#"},
        "fields": {"title": TITLE},
    },
    "iss561-croissant": {
        "issues": [561],
        **EMBEDDED,
        "namespaces": {"http://mlcommons.org/croissant/"},
        "fields": doc(license=LICENSE, object_type="Dataset", object_content_identifier={DATA_URL}),
    },
    "iss331-csvw-columns": {
        "issues": [331],
        **EMBEDDED,
        "fields": {"title": TITLE, "measured_variable": {"time", "sea_surface_temperature"}},
    },
    # ---------------- Dublin Core in HTML meta tags
    "iss249-plain-meta-title": {"issues": [249], "fields": {"title": TITLE, "summary": DESCRIPTION}},
    "iss264-dc-case-insensitive": {
        "issues": [264],
        "fields": {"title": TITLE, "summary": DESCRIPTION, "creator": {CREATOR}, "publication_date": DATE},
    },
    "iss164-dc-multiple-identifiers": {
        "issues": [164, 166],
        # the second DC.identifier must not be dropped
        "fields": {"title": TITLE, "object_identifier": BASE + "/pid-fuji-test/"},
    },
    "iss169-dcterms-relations": {
        "issues": [169],
        "fields": {
            "title": TITLE,
            "related_resources": {
                "https://doi.org/10.1234/fuji-test-collection": "isPartOf",
                "https://doi.org/10.1234/fuji-test-paper": "references",
                "https://doi.org/10.1234/fuji-test-v1": "isVersionOf",
                "https://doi.org/10.1234/fuji-test-part1": "hasPart",
                "https://doi.org/10.1234/fuji-test-software": "requires",
                "https://doi.org/10.1234/fuji-test-review": "isReferencedBy",
            },
        },
    },
    "iss175-dc-rights-license": {"issues": [175], "fields": {"title": TITLE, "license": LICENSE}},
    # ---------------- oai_dc (OpenAIRE guidelines)
    "iss486-oai-dc-openaire-rights": {
        "issues": [486],
        "sources": {"XML_NEGOTIATED"},
        "offered": {CN_XML},
        "fields": {
            "title": TITLE,
            "access_level": "info:eu-repo/semantics/embargoedAccess",
            "license": LICENSE,
        },
    },
    # ---------------- DCAT / RDF
    "iss186-dcat-distribution-bytesize": {
        "issues": [186],
        "fields": {"title": TITLE, "object_content_details": {DATA_URL: {"type": "text/csv", "size": "2048"}}},
    },
    "iss183-dcat-accessrights-statement": {
        "issues": [183],
        # the RightsStatement node or its description
        "fields": {"title": TITLE, "access_level": (LANDING + "#rights", "Access is open to everyone.")},
    },
    "iss187-rdflicense": {
        "issues": [187],
        "fields": {"title": TITLE, "license": "http://purl.org/NET/rdflicense/cc-by4.0"},
    },
    "iss451-odrl-haspolicy": {"issues": [451], "fields": {"title": TITLE, "access_level": LANDING + "#policy"}},
    # own DCAT documents without byteSize
    "iss283-dcat-plus-other-resources": {"issues": [283], "fields": DOC_DCAT_NO_SIZE},
    "iss284-dcat-as-jsonld": {"issues": [284], "fields": DOC_DCAT_NO_SIZE},
    "iss226-skos-conceptscheme": {
        "issues": [226],
        "fields": {
            "title": "F-UJI Test Vocabulary: Sea Surface Parameters",
            "summary": "A small SKOS concept scheme used as a stable fixture for F-UJI tests.",
            "creator": {CREATOR},
            "publisher": {PUBLISHER},
            "publication_date": DATE,
            "license": LICENSE,
        },
    },
    "iss95-owl-ontology": {
        "issues": [95],
        "fields": {
            "title": "F-UJI Test Ontology",
            "summary": "A minimal OWL ontology used as a stable fixture for F-UJI tests.",
            "creator": {CREATOR},
            "publisher": {PUBLISHER},
            "publication_date": DATE,
            "license": LICENSE,
        },
    },
    # ---------------- XML standards
    "iss210-iso19115-2": {
        "issues": [210],
        "sources": {"XML_NEGOTIATED"},
        "offered": {CN_XML},
        "fields": DOC_ISO19139,
    },
    "iss604-datacite-xml-sizes-formats": {
        "issues": [604, 550, 310],
        "fields": {"title": TITLE, "object_format": {"text/csv"}, "object_size": "2048"},
    },
    "iss550-datacite-json-sizes-formats": {
        "issues": [550, 604, 310],
        "fields": {"title": TITLE, "object_format": {"text/csv"}, "object_size": "2048"},
    },
    "iss543-eml-2-1-1": {
        "issues": [543],
        "open": True,
        "sources": {"XML_NEGOTIATED"},
        "offered": {CN_XML},
        "fields": DOC_EML,
    },
    "iss543-eml-citations": {
        "issues": [543],
        "open": True,
        "fields": {
            "title": TITLE,
            "related_resources": {
                "https://doi.org/10.1234/fuji-test-usage": None,
                "https://doi.org/10.1234/fuji-test-cited": None,
            },
        },
    },
    # ---------------- spatial and temporal coverage (#537, #538)
    "iss538-schemaorg-coverage": {"issues": [538, 537], **EMBEDDED, "fields": COVERAGE},
    "iss538-datacite-coverage": {"issues": [538], "fields": COVERAGE},
    "iss538-iso19139-coverage": {"issues": [538], "fields": COVERAGE},
    "iss538-eml-coverage": {"issues": [538], "fields": COVERAGE},
    "iss538-ddi-coverage": {"issues": [538], "fields": COVERAGE},
    "iss537-dcat-coverage": {"issues": [537], "fields": COVERAGE},
    "iss537-dc-meta-coverage": {"issues": [537], "fields": COVERAGE},
}
