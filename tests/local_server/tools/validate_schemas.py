# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Validate the XML/JSON test documents in web/_shared/ against their official schemas.

The schemas are loaded from the official locations of the standards bodies, so this needs network
access. It is therefore not part of the normal (offline) test run; run it directly or via
``FUJI_TEST_VALIDATE_SCHEMAS=1 pytest tests/local_server/test_schemas.py``.

Usage::

    python tests/local_server/tools/validate_schemas.py              # all documents
    python tests/local_server/tools/validate_schemas.py mods.xml     # selected documents
    python tests/local_server/tools/validate_schemas.py --mirror mirror.json

``--mirror`` takes a JSON object {"<URL prefix>": "<local directory>"} to use local copies of the
schemas instead of downloading them (e.g. clones of the standards' GitHub repositories).

Requires: xmlschema, lxml, (optional) jsonschema
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

SHARED = Path(__file__).resolve().parent.parent / "web" / "_shared"
LANDING, BASE = "http://127.0.0.1:8000/record/", "http://127.0.0.1:8000"


@dataclass
class Schema:
    url: str
    kind: str = "xsd"  # xsd | xsd11 | rng | json
    note: str = ""
    # (element tag in Clark notation, schema URL) of embedded records validated separately; wrapper schemas such as METS
    # accept them with processContents="lax" and would not report their errors
    embedded: tuple[tuple[str, str], ...] = ()
    # namespace replacements applied to the document before validation, for documents in a namespace
    # variant whose schema is only available under another namespace with identical structure
    namespace_map: tuple[tuple[str, str], ...] = ()


OAI_DC = "http://www.openarchives.org/OAI/2.0/oai_dc/"
DATACITE = "http://datacite.org/schema/kernel-4"
DATACITE_XSD = "https://schema.datacite.org/meta/kernel-4.5/metadata.xsd"

# Official schema locations (entry points that load all modules a document uses)
SCHEMAS: dict[str, Schema] = {
    "datacite.xml": Schema("https://schema.datacite.org/meta/kernel-4.5/metadata.xsd"),
    "oai_dc.xml": Schema("http://www.openarchives.org/OAI/2.0/oai_dc.xsd"),
    "iso19139.xml": Schema(
        "https://schemas.isotc211.org/19139/-/gmx/1.0/gmx.xsd", note="gmx entry point, needed for gmx:Anchor"
    ),
    "iso19115-3.xml": Schema(
        "https://schemas.isotc211.org/19115/-3/mds/2.0/mds.xsd", note="mds loads all 19115-3 modules"
    ),
    "ddi-codebook.xml": Schema("https://ddialliance.org/Specification/DDI-Codebook/2.5/XMLSchema/codebook.xsd"),
    "ddi3-studyunit.xml": Schema("https://ddialliance.org/Specification/DDI-Lifecycle/3.2/XMLSchema/instance.xsd"),
    "mods.xml": Schema("https://www.loc.gov/standards/mods/v3/mods-3-7.xsd"),
    "mets.xml": Schema(
        "https://www.loc.gov/standards/mets/mets.xsd",
        note="embedded MODS validated separately against MODS 3.7",
        embedded=(("{http://www.loc.gov/mods/v3}mods", "https://www.loc.gov/standards/mods/v3/mods-3-7.xsd"),),
    ),
    "eml.xml": Schema("https://eml.ecoinformatics.org/eml-2.2.0/eml.xsd"),
    "cmdi.xml": Schema(
        "https://catalog.clarin.eu/ds/ComponentRegistry/rest/registry/1.x/profiles/clarin.eu:cr1:p_1288172614026/xsd",
        note="profile schema (OLAC-DcmiTerms), imports the CMDI envelope",
    ),
    "dif.xml": Schema("http://gcmd.gsfc.nasa.gov/Aboutus/xml/dif/dif_v10.2.xsd"),
    "ead.xml": Schema("https://www.loc.gov/ead/ead.xsd"),
    "tei.xml": Schema("https://www.tei-c.org/release/xml/tei/custom/schema/relaxng/tei_all.rng", kind="rng"),
    "spase.xml": Schema("https://spase-group.org/data/schema/spase-2.8.0.xsd", kind="xsd11", note="XSD 1.1 schema"),
    "spase-2.7.xml": Schema("https://spase-group.org/data/schema/spase-2_7_0.xsd", kind="xsd11", note="XSD 1.1 schema"),
    "datacite.json": Schema(
        "https://raw.githubusercontent.com/datacite/schema/master/source/json/kernel-4.3/datacite_4.3_schema.json",
        kind="json",
        note="no JSON schema exists for kernel-4.5; checked against 4.3 with publisher.name as string and "
        "publicationYear as string, admin fields (id, url, contentUrl, providerId, clientId, agency, state) excluded",
    ),
    "datacite-4.3.json": Schema(
        "https://raw.githubusercontent.com/datacite/schema/master/source/json/kernel-4.3/datacite_4.3_schema.json",
        kind="json",
        note="kernel-4.3 style (publisher as string), admin fields excluded",
    ),
    "datacite-4.2.json": Schema(
        "https://raw.githubusercontent.com/datacite/schema/master/source/json/kernel-4.2/datacite_4.2_schema.json",
        kind="json",
        note="kernel-4.2 style (rightsURI, schemeURI, affiliations), admin fields excluded",
    ),
    # ---------------- documents of the records derived from GitHub issues (issue_records.py)
    "iss210-iso19115-2/iso19115-2.xml": Schema(
        "https://schemas.isotc211.org/19115/-2/gmi/1.0/gmi.xsd",
        note="ISO/TS 19139-2 documents use the namespace http://www.isotc211.org/2005/gmi; ISO publishes the "
        "schema under http://standards.iso.org/iso/19115/-2/gmi/1.0 (same structure), so the namespace is "
        "swapped for validation",
        namespace_map=(("http://www.isotc211.org/2005/gmi", "http://standards.iso.org/iso/19115/-2/gmi/1.0"),),
    ),
    "iss538-iso19139-coverage/iso19139-coverage.xml": Schema("https://schemas.isotc211.org/19139/-/gmx/1.0/gmx.xsd"),
    "iss604-datacite-xml-sizes-formats/datacite-sizes.xml": Schema(
        "https://schema.datacite.org/meta/kernel-4.5/metadata.xsd"
    ),
    "iss538-datacite-coverage/datacite-coverage.xml": Schema(
        "https://schema.datacite.org/meta/kernel-4.5/metadata.xsd"
    ),
    "iss486-oai-dc-openaire-rights/oai_dc-openaire.xml": Schema("http://www.openarchives.org/OAI/2.0/oai_dc.xsd"),
    # envelopes: the envelope schema accepts any record (lax), so the wrapped record is validated separately
    "env-oai-pmh-oai-dc/oai-pmh.xml": Schema(
        "http://www.openarchives.org/OAI/2.0/OAI-PMH.xsd",
        embedded=((f"{{{OAI_DC}}}dc", "http://www.openarchives.org/OAI/2.0/oai_dc.xsd"),),
    ),
    "env-oai-pmh-datacite/oai-pmh.xml": Schema(
        "http://www.openarchives.org/OAI/2.0/OAI-PMH.xsd", embedded=((f"{{{DATACITE}}}resource", DATACITE_XSD),)
    ),
    "env-oai-datacite/oai_datacite.xml": Schema(
        "http://schema.datacite.org/oai/oai-1.1/oai.xsd", embedded=((f"{{{DATACITE}}}resource", DATACITE_XSD),)
    ),
    "env-oai-pmh-oai-datacite/oai-pmh.xml": Schema(
        "http://www.openarchives.org/OAI/2.0/OAI-PMH.xsd",
        embedded=(
            ("{http://schema.datacite.org/oai/oai-1.1/}oai_datacite", "http://schema.datacite.org/oai/oai-1.1/oai.xsd"),
            (f"{{{DATACITE}}}resource", DATACITE_XSD),
        ),
    ),
    "env-csw-iso19139/csw.xml": Schema(
        "http://schemas.opengis.net/csw/2.0.2/CSW-discovery.xsd",
        embedded=(
            ("{http://www.isotc211.org/2005/gmd}MD_Metadata", "https://schemas.isotc211.org/19139/-/gmx/1.0/gmx.xsd"),
        ),
    ),
    "env-didl-mods/didl.xml": Schema(
        "http://standards.iso.org/ittf/PubliclyAvailableStandards/MPEG-21_schema_files/did/didl.xsd",
        embedded=(("{http://www.loc.gov/mods/v3}mods", "https://www.loc.gov/standards/mods/v3/mods-3-7.xsd"),),
    ),
    "iss538-ddi-coverage/ddi-coverage.xml": Schema(
        "https://ddialliance.org/Specification/DDI-Codebook/2.5/XMLSchema/codebook.xsd"
    ),
    "iss538-eml-coverage/eml-coverage.xml": Schema("https://eml.ecoinformatics.org/eml-2.2.0/eml.xsd"),
    "iss543-eml-citations/eml-citations.xml": Schema("https://eml.ecoinformatics.org/eml-2.2.0/eml.xsd"),
    "iss543-eml-2-1-1/eml-211.xml": Schema(
        "https://raw.githubusercontent.com/NCEAS/eml/RELEASE_EML_2_1_1/eml.xsd",
        note="EML 2.1.1 (tag RELEASE_EML_2_1_1)",
    ),
    "iss550-datacite-json-sizes-formats/datacite-sizes.json": Schema(
        "https://raw.githubusercontent.com/datacite/schema/master/source/json/kernel-4.3/datacite_4.3_schema.json",
        kind="json",
        note="kernel-4.3 style, admin fields excluded",
    ),
}
# fields DataCite content negotiation adds to the schema-conformant DataCite JSON
DATACITE_CN_FIELDS = {"id", "url", "contentUrl", "providerId", "clientId", "agency", "state"}


def load_document(name: str) -> str:
    """'datacite.xml' is a shared document, 'iss210-iso19115-2/iso19115-2.xml' a record's own file."""
    path = SHARED.parent / name if "/" in name else SHARED / name
    return path.read_text(encoding="utf-8").replace("{{LANDING}}", LANDING).replace("{{BASE}}", BASE)


# schema locations that moved: imports inside official schemas still use the old URL, which now answers with a
# redirect to an HTML page or not at all (oai_dc.xsd imports the Dublin Core schema from http://dublincore.org/...)
MOVED_LOCATIONS = {
    "http://dublincore.org/schemas/": "https://www.dublincore.org/schemas/",
}


def make_mapper(mirror: dict[str, str] | None):
    def mapper(uri: str) -> str:
        for prefix, local in sorted((mirror or {}).items(), key=lambda kv: -len(kv[0])):
            if uri.startswith(prefix):
                return Path(local, uri[len(prefix) :]).as_uri()
        for old, new in MOVED_LOCATIONS.items():
            if uri.startswith(old):
                return new + uri[len(old) :]
        return uri

    return mapper


def fetch(url: str, mapper) -> bytes:
    url = mapper(url) if mapper else url
    with urllib.request.urlopen(url, timeout=120) as response:
        return response.read()


def validate(name: str, mirror: dict[str, str] | None = None) -> tuple[str, list[str]]:
    """Returns (status, messages); status is VALID, INVALID or SCHEMA UNAVAILABLE."""
    schema = SCHEMAS[name]
    mapper = make_mapper(mirror)
    text = load_document(name)
    for old, new in schema.namespace_map:
        text = text.replace(f'"{old}"', f'"{new}"')
    try:
        if schema.kind == "json":
            import jsonschema

            definition = json.loads(fetch(schema.url, mapper))
            doc = {k: v for k, v in json.loads(text).items() if k not in DATACITE_CN_FIELDS}
            # kernel-4.5 publisher object vs. the older JSON schema 4.3 (string)
            if isinstance(doc.get("publisher"), dict):
                doc["publisher"] = doc["publisher"].get("name")
            if isinstance(doc.get("publicationYear"), int):
                doc["publicationYear"] = str(doc["publicationYear"])
            errors = list(jsonschema.Draft7Validator(definition).iter_errors(doc))
            return ("VALID", []) if not errors else ("INVALID", [f"{list(e.path)}: {e.message}" for e in errors])
        if schema.kind == "rng":
            from lxml import etree

            rng = etree.RelaxNG(etree.fromstring(fetch(schema.url, mapper)))
            ok = rng.validate(etree.fromstring(text.encode("utf-8")))
            return ("VALID", []) if ok else ("INVALID", [f"line {e.line}: {e.message}" for e in rng.error_log])
        import xmlschema

        cls = xmlschema.XMLSchema11 if schema.kind == "xsd11" else xmlschema.XMLSchema10
        xsd = cls(mapper(schema.url) if mapper else schema.url, uri_mapper=mapper)
        errors = [str(e.reason or e).splitlines()[0] for e in xsd.iter_errors(text.encode("utf-8"))]
        if schema.embedded:
            from lxml import etree

            root = etree.fromstring(text.encode("utf-8"))
            for tag, url in schema.embedded:
                inner = xmlschema.XMLSchema10(mapper(url) if mapper else url, uri_mapper=mapper)
                for node in root.iter(tag):
                    errors += [
                        f"embedded {etree.QName(node).localname}: {str(e.reason or e).splitlines()[0]}"
                        for e in inner.iter_errors(etree.tostring(node))
                    ]
        return ("VALID", []) if not errors else ("INVALID", errors)
    except (OSError, ValueError) as e:  # network / schema loading problems
        return "SCHEMA UNAVAILABLE", [f"{type(e).__name__}: {e}"]
    except Exception as e:
        return "SCHEMA UNAVAILABLE", [f"{type(e).__name__}: {str(e).splitlines()[0]}"]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("documents", nargs="*", help="file names in web/_shared (default: all)")
    parser.add_argument("--mirror", help="JSON file mapping URL prefixes to local directories")
    args = parser.parse_args(argv)
    mirror = json.loads(Path(args.mirror).read_text()) if args.mirror else None
    names = args.documents or list(SCHEMAS)
    failed = False
    for name in names:
        status, messages = validate(name, mirror)
        failed |= status != "VALID"
        print(f"{name:22} {status:18} {SCHEMAS[name].url}")
        for msg in messages[:5]:
            print(f"    {msg[:200]}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
