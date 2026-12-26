# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Generates the JSON-LD variant records below web/ (the output is checked in).

Usage: python tests/local_server/tools/gen_jsonld_variants.py tests/local_server/web
"""

import json
import os
import sys

WEB = sys.argv[1]
L = "{{LANDING}}"
TITLE = "F-UJI Test Dataset: Sea Surface Temperature Sample"
DESC = "Synthetic sea surface temperature time series used as a stable fixture for F-UJI tests."
LIC = "https://creativecommons.org/licenses/by/4.0/"
ORCID = "https://orcid.org/0000-0002-1825-0097"
ORG = "{{BASE}}/#publisher"
DIST = L + "#distribution-csv"
CTX = "https://schema.org/"


def dataset_props(nested=True):
    d = {
        "@id": L,
        "identifier": L,
        "url": L,
        "name": TITLE,
        "description": DESC,
        "datePublished": "2024-01-03",
        "keywords": ["sea surface temperature", "test data"],
        "license": LIC,
        "isAccessibleForFree": True,
    }
    if nested:
        d["creator"] = {"@type": "Person", "@id": ORCID, "name": "Jane Doe"}
        d["publisher"] = {"@type": "Organization", "@id": ORG, "name": "F-UJI Test Repository"}
        d["distribution"] = {
            "@type": "DataDownload",
            "@id": DIST,
            "contentUrl": L + "data.csv",
            "encodingFormat": "text/csv",
        }
    else:
        d["creator"] = {"@id": ORCID}
        d["publisher"] = {"@id": ORG}
        d["distribution"] = {"@id": DIST}
    return d


PERSON = {"@id": ORCID, "@type": "Person", "name": "Jane Doe"}
ORGN = {"@id": ORG, "@type": "Organization", "name": "F-UJI Test Repository"}
DISTN = {"@id": DIST, "@type": "DataDownload", "contentUrl": L + "data.csv", "encodingFormat": "text/csv"}
WEBPAGE = {"@id": L + "#webpage", "@type": "WebPage", "url": L, "name": "Landing page"}
BREAD = {
    "@context": CTX,
    "@type": "BreadcrumbList",
    "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Home", "item": "{{BASE}}/"},
        {"@type": "ListItem", "position": 2, "name": "Dataset", "item": L},
    ],
}
SITE_ORG = {"@context": CTX, "@type": "Organization", "@id": ORG, "name": "F-UJI Test Repository", "url": "{{BASE}}/"}


def ds(**extra):
    d = {"@context": CTX, "@type": "Dataset"}
    d.update(dataset_props())
    d.update(extra)
    return d


def flat_graph(*extra_nodes, ctx=CTX):
    g = [dict({"@type": "Dataset"}, **dataset_props(nested=False)), PERSON, ORGN, DISTN, *extra_nodes]
    return {"@context": ctx, "@graph": g}


def expanded():
    S = "http://schema.org/"
    return [
        {
            "@id": L,
            "@type": [S + "Dataset"],
            S + "name": [{"@value": TITLE}],
            S + "description": [{"@value": DESC}],
            S + "identifier": [{"@value": L}],
            S + "url": [{"@id": L}],
            S + "datePublished": [{"@value": "2024-01-03"}],
            S + "keywords": [{"@value": "sea surface temperature"}, {"@value": "test data"}],
            S + "license": [{"@id": LIC}],
            S + "creator": [{"@id": ORCID, "@type": [S + "Person"], S + "name": [{"@value": "Jane Doe"}]}],
            S + "publisher": [
                {"@id": ORG, "@type": [S + "Organization"], S + "name": [{"@value": "F-UJI Test Repository"}]}
            ],
            S + "distribution": [
                {
                    "@id": DIST,
                    "@type": [S + "DataDownload"],
                    S + "contentUrl": [{"@id": L + "data.csv"}],
                    S + "encodingFormat": [{"@value": "text/csv"}],
                }
            ],
        }
    ]


def prefixed():
    d = {"@context": {"schema": "http://schema.org/"}, "@type": "schema:Dataset", "@id": L}
    for k, v in dataset_props().items():
        if k == "@id":
            continue
        if isinstance(v, dict):
            v = {
                ("schema:" + kk if not kk.startswith("@") else kk): (("schema:" + vv) if kk == "@type" else vv)
                for kk, vv in v.items()
            }
        d["schema:" + k] = v
    d["schema:license"] = {"@id": LIC}
    d["schema:url"] = {"@id": L}
    return d


VARIANTS = {
    # name: (description, [script blocks])
    "emb-jsonld-graph": ("@graph with flat nodes, references via @id", [flat_graph()]),
    "emb-jsonld-graph-webpage": (
        "@graph like WordPress/Yoast: WebPage with mainEntity -> Dataset, plus Organization, BreadcrumbList",
        [
            {
                "@context": CTX,
                "@graph": [
                    dict(WEBPAGE, mainEntity={"@id": L}, publisher={"@id": ORG}),
                    dict({"@type": "Dataset"}, **dataset_props(nested=False)),
                    PERSON,
                    ORGN,
                    DISTN,
                    {k: v for k, v in BREAD.items() if k != "@context"},
                ],
            }
        ],
    ),
    "emb-jsonld-mainentity": (
        "WebPage with nested mainEntity Dataset",
        [dict(WEBPAGE, **{"@context": CTX, "mainEntity": dict({"@type": "Dataset"}, **dataset_props())})],
    ),
    "emb-jsonld-about": (
        "ItemPage with the Dataset under about",
        [
            {
                "@context": CTX,
                "@type": "ItemPage",
                "@id": L + "#webpage",
                "about": dict({"@type": "Dataset"}, **dataset_props()),
            }
        ],
    ),
    "emb-jsonld-array": ("top-level JSON array of nodes, each with its own @context", [[dict(ds()), SITE_ORG]]),
    "emb-jsonld-array-noise-first": ("top-level array, Dataset not first", [[SITE_ORG, BREAD, ds()]]),
    "emb-jsonld-multi-script": ("several <script> blocks, Dataset in the first", [ds(), SITE_ORG, BREAD]),
    "emb-jsonld-multi-script-noise-first": ("several <script> blocks, Dataset in the last", [SITE_ORG, BREAD, ds()]),
    "emb-jsonld-http-context": (
        '"@context": "http://schema.org" (http, no trailing slash)',
        [ds(**{"@context": "http://schema.org"})],
    ),
    "emb-jsonld-context-object": (
        '"@context": {"@vocab": "https://schema.org/"} (kein Remote-Kontext)',
        [ds(**{"@context": {"@vocab": "https://schema.org/"}})],
    ),
    "emb-jsonld-context-array": (
        '"@context": ["https://schema.org/", {...}] (list)',
        [ds(**{"@context": ["https://schema.org/", {"dcterms": "http://purl.org/dc/terms/"}]})],
    ),
    "emb-jsonld-prefixed": ('prefixed form: {"schema": "http://schema.org/"} and schema:name', [prefixed()]),
    "emb-jsonld-expanded": ("fully expanded JSON-LD without @context", [expanded()]),
    "emb-jsonld-type-array": ('"@type": ["Dataset", "CreativeWork"]', [ds(**{"@type": ["Dataset", "CreativeWork"]})]),
    "emb-jsonld-catalog": (
        "DataCatalog with embedded dataset",
        [
            {
                "@context": CTX,
                "@type": "DataCatalog",
                "@id": "{{BASE}}/#catalog",
                "name": "F-UJI Test Catalog",
                "dataset": [dict({"@type": "Dataset"}, **dataset_props())],
            }
        ],
    ),
    "emb-jsonld-included-in-catalog": (
        "Dataset with includedInDataCatalog",
        [ds(includedInDataCatalog={"@type": "DataCatalog", "name": "F-UJI Test Catalog", "url": "{{BASE}}/"})],
    ),
    "emb-jsonld-identifier-propertyvalue": (
        "identifier as PropertyValue",
        [ds(identifier={"@type": "PropertyValue", "propertyID": "URL", "value": L})],
    ),
    "emb-jsonld-creator-list": (
        "creator as @list (ordered author list)",
        [
            ds(
                creator={
                    "@list": [
                        {"@type": "Person", "@id": ORCID, "name": "Jane Doe"},
                        {"@type": "Person", "name": "John Roe"},
                    ]
                }
            )
        ],
    ),
    "emb-jsonld-reverse": (
        "@reverse: DataCatalog points to the Dataset via @reverse",
        [
            {
                "@context": CTX,
                "@type": "DataCatalog",
                "@id": "{{BASE}}/#catalog",
                "name": "F-UJI Test Catalog",
                "@reverse": {"includedInDataCatalog": dict({"@type": "Dataset"}, **dataset_props())},
            }
        ],
    ),
    "emb-jsonld-haspart": (
        "Dataset with hasPart sub-datasets (several datasets on the page, parent @id = landing page)",
        [
            ds(
                hasPart=[
                    {
                        "@type": "Dataset",
                        "@id": L + "part-1",
                        "name": "Part 1: January subset",
                        "license": "https://creativecommons.org/publicdomain/zero/1.0/",
                    },
                    {"@type": "Dataset", "@id": L + "part-2", "name": "Part 2: February subset"},
                ]
            )
        ],
    ),
    "emb-jsonld-two-datasets-related-first": (
        "two separate datasets, the related one (other @id) comes first",
        [
            [
                {
                    "@context": CTX,
                    "@type": "Dataset",
                    "@id": "{{BASE}}/other-dataset/",
                    "name": "Related Dataset (should not win)",
                    "license": "https://creativecommons.org/publicdomain/zero/1.0/",
                },
                ds(),
            ]
        ],
    ),
    "emb-jsonld-pid-id": (
        "@id is a PID (local resolver /pid-fuji-test/ -> 302 to this page), url is the landing page",
        [ds(**{"@id": "{{BASE}}/pid-fuji-test/", "identifier": "{{BASE}}/pid-fuji-test/", "url": L})],
    ),
    "emb-jsonld-no-id": ("Dataset as blank node without @id", [{k: v for k, v in ds().items() if k != "@id"}]),
}

RAW = {
    "emb-jsonld-cdata": (
        (
            "JSON-LD wrapped in a CDATA comment (Drupal/older CMS). Deliberately NOT conformant in text/html: "
            "the script content is not valid JSON; tests F-UJI's robustness against real-world pages"
        ),
        '  <script type="application/ld+json">\n  //<![CDATA[\n'
        + json.dumps(ds(), indent=2)
        + "\n  //]]>\n  </script>",
    ),
}

HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>F-UJI Test Dataset ({name})</title>
  <!-- {desc} -->
{scripts}
</head>
<body><h1>F-UJI Test Dataset ({name})</h1><p>{desc_html}</p></body>
</html>
"""
for name, (desc, blocks) in VARIANTS.items():
    os.makedirs(os.path.join(WEB, name), exist_ok=True)
    scripts = "\n".join(
        '  <script type="application/ld+json">\n'
        + "\n".join("  " + line for line in json.dumps(b, indent=2, ensure_ascii=False).splitlines())
        + "\n  </script>"
        for b in blocks
    )
    with open(os.path.join(WEB, name, "index.html"), "w") as f:
        f.write(
            HTML.format(
                name=name,
                desc=desc.replace("--", "-"),
                desc_html=desc.replace("<", "&lt;").replace(">", "&gt;"),
                scripts=scripts,
            )
        )

for name, (desc, scripts) in RAW.items():
    os.makedirs(os.path.join(WEB, name), exist_ok=True)
    with open(os.path.join(WEB, name, "index.html"), "w") as f:
        f.write(
            HTML.format(
                name=name,
                desc=desc.replace("--", "-"),
                desc_html=desc.replace("<", "&lt;").replace(">", "&gt;"),
                scripts=scripts,
            )
        )

# graph form also via content negotiation and signposting
shared = os.path.join(WEB, "_shared")
os.makedirs(shared, exist_ok=True)
with open(os.path.join(shared, "schemaorg-graph.jsonld"), "w") as f:
    json.dump(flat_graph(), f, indent=2)
    f.write("\n")
for name, cfg in {
    "cn-schemaorg-graph": {
        "description": "schema.org as @graph, only via content negotiation",
        "conneg": {"application/ld+json": "schemaorg-graph.jsonld"},
    },
    "pid-fuji-test": {
        "description": "local PID resolver (like doi.org): 302 to emb-jsonld-pid-id",
        "redirect": "{{BASE}}/emb-jsonld-pid-id/",
    },
    "sp-schemaorg-graph": {
        "description": "schema.org as @graph, only via signposting",
        "link_header": [
            {"href": "{{LANDING}}", "rel": "cite-as"},
            {"href": "schemaorg-graph.jsonld", "rel": "describedby", "type": "application/ld+json"},
        ],
    },
}.items():
    os.makedirs(os.path.join(WEB, name), exist_ok=True)
    with open(os.path.join(WEB, name, "_record.json"), "w") as f:
        json.dump(cfg, f, indent=2)
        f.write("\n")
print(len(VARIANTS) + 2, "records")
