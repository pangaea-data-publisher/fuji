# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""mime_helper: content types on three levels (claimed, declared, detected).

* ``identify_content_types`` - the types the content itself shows (s-uji, without file name): the type of
  the data first, then the types of the files in an archive; [] if nothing is proven by the content
* ``normalize_content_type``, ``content_type_family``, ``is_content_type_conflict`` - comparison of types

The cases which need content signatures beyond DROID/Tika (JSON-LD arrays, Turtle with PREFIX, Linkset,
CSL-JSON, Atom entries) are taken from ``signatures/custom/basic.xml``; they are skipped if s-uji runs
without it.
"""

from __future__ import annotations

import io
import zipfile

import pytest

from fuji_server.helper import mime_helper
from fuji_server.helper.mime_helper import (
    content_type_family,
    identify_content_types,
    is_content_type_conflict,
    normalize_content_type,
)


def _real_suji() -> bool:
    return hasattr(mime_helper.FILE_MATCHER, "CONTAINER_PUIDS")


def _basic_signatures() -> bool:
    """s-uji loaded signatures/custom/basic.xml (application/linkset+json is defined there only)."""
    return _real_suji() and "application/linkset+json" in getattr(mime_helper.FILE_MATCHER, "formats", {})


needs_suji = pytest.mark.skipif(not _real_suji(), reason="s-uji is not installed (only a test stub)")
needs_basic = pytest.mark.skipif(not _basic_signatures(), reason="s-uji runs without signatures/custom/basic.xml")

RDF_XML = (
    b'<?xml version="1.0"?>\n<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
    b'xmlns:dct="http://purl.org/dc/terms/"><rdf:Description rdf:about="https://example.org/d">'
    b"<dct:title>T</dct:title></rdf:Description></rdf:RDF>"
)
HTML = b"<!DOCTYPE html><html><head><title>Login</title></head><body><form>login</form></body></html>"


# ------------------------------------------------------------------ normalize / family / conflict
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Application/XML; charset=utf-8", "application/xml"),
        ('application/ld+json;profile="https://w3id.org/ro/crate/1.1"', "application/ld+json"),
        ("  text/csv  ", "text/csv"),
        ("", None),
        (None, None),
    ],
)
def test_normalize_content_type(value, expected):
    assert normalize_content_type(value) == expected


@pytest.mark.parametrize(
    ("mime", "family"),
    [
        ("text/html", "html"),
        ("application/xhtml+xml", "html"),
        ("application/json", "json"),
        ("application/ld+json", "json"),
        ("application/linkset+json", "json"),
        ("application/x-ro-crate+json", "json"),
        ("application/xml", "xml"),
        ("text/xml", "xml"),
        ("application/rdf+xml", "xml"),
        ("application/vnd.datacite.datacite+xml", "xml"),
        ("text/turtle", "rdf-text"),
        ("application/n-triples", "rdf-text"),
        ("text/csv", "text/csv"),
        (None, None),
    ],
)
def test_content_type_family(mime, family):
    assert content_type_family(mime) == family


@pytest.mark.parametrize(
    ("declared", "detected", "conflict"),
    [
        # another family: an HTML error page sent as JSON, XML or RDF
        ("application/json", "text/html", True),
        ("application/rdf+xml", "text/html", True),
        ("application/xhtml+xml", "application/xml", True),
        ("text/csv", "application/zip", True),
        # a generic type of the same family is refined, not contradicted
        ("application/xml", "application/rdf+xml", False),
        ("application/json", "application/ld+json", False),
        ("application/ld+json", "application/x-ro-crate+json", False),
        ("text/turtle", "application/n-triples", False),
        # types without a family never conflict, neither declared nor detected
        ("text/plain", "application/ld+json", False),
        ("application/octet-stream", "application/zip", False),
        (None, "text/html", False),
        ("text/csv", "text/plain", False),  # s-uji detects CSV as plain text
        ("application/json", None, False),
        # parameters and case do not matter
        ("Application/JSON; charset=utf-8", "application/json", False),
    ],
)
def test_is_content_type_conflict(declared, detected, conflict):
    assert is_content_type_conflict(declared, detected) is conflict


# ------------------------------------------------------------------ identify_content_types
def test_identify_content_types_without_content():
    assert identify_content_types(b"") == []
    assert identify_content_types(None) == []


@needs_suji
@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (RDF_XML, "application/rdf+xml"),
        (HTML, "text/html"),
        (b'<?xml version="1.0"?><resource xmlns="http://datacite.org/schema/kernel-4"/>', "application/xml"),
        (
            b'<?xml version="1.0"?>\n<feed xmlns="http://www.w3.org/2005/Atom"><title>t</title></feed>',
            "application/atom+xml",
        ),
        (b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n%%EOF\n", "application/pdf"),
        (b"station,date,temp\nA,2024-01-01,3.4\n", "text/plain"),  # CSV: plain text by content
    ],
)
def test_identify_content_types_from_the_content(content, expected):
    detected = identify_content_types(content)
    assert detected[:1] == [expected], detected


@needs_suji
def test_identify_content_types_ignores_placeholders():
    """Content of no known format: s-uji answers application/octet-stream, which says nothing."""
    assert identify_content_types(b"FUJI" + bytes(range(256)) * 8) == []


@needs_suji
def test_identify_content_types_lists_archive_members():
    """The archive first, then the files in it (also those identified by name only, e.g. CSV), no duplicates."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("a.pdf", b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n%%EOF\n")
        zf.writestr("b.pdf", b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n%%EOF\n")
        zf.writestr("table.csv", "x,y\n1,2\n")
    detected = identify_content_types(buffer.getvalue())
    assert detected[0] == "application/zip"
    assert detected.count("application/pdf") == 1
    assert "text/csv" in detected
    assert all("/" in t and not t.startswith("fmt/") for t in detected)


@needs_suji
def test_identify_content_types_does_not_use_the_file_name():
    """identify_file uses the file name as evidence, identify_content_types does not: the extension .ttl
    does not make plain text Turtle."""
    text = b"This dataset contains measurements of temperature.\n"
    assert identify_content_types(text) == ["text/plain"]


# ------------------------------------------------------------------ signatures/custom/basic.xml
@needs_basic
@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (b'{"@context": "https://schema.org/", "@type": "Dataset"}', "application/ld+json"),
        (b'[{"@context": "https://schema.org/", "@type": "Dataset"}]', "application/ld+json"),
        (b'{"@graph": [{"@id": "x", "@type": "Dataset"}]}', "application/ld+json"),
        (b'{"@context": "https://w3id.org/ro/crate/1.1/context", "@graph": []}', "application/x-ro-crate+json"),
        (b'{"linkset": [{"anchor": "https://example.org/"}]}', "application/linkset+json"),
        (
            b'{"type": "dataset", "id": "https://doi.org/10.5072/x", "issued": {"date-parts": [[2024, 1, 3]]}}',
            "application/vnd.citationstyles.csl+json",
        ),
        (b'{"id": "10.5072/x", "types": {"resourceTypeGeneral": "Dataset"}}', "application/json"),
        (b'@prefix dct: <http://purl.org/dc/terms/> .\n<https://example.org/d> dct:title "T" .\n', "text/turtle"),
        (b'PREFIX dct: <http://purl.org/dc/terms/>\n<https://example.org/d> dct:title "T" .\n', "text/turtle"),
        (b'<https://example.org/d> <http://purl.org/dc/terms/title> "T" .\n', "application/n-triples"),
        (
            b'<https://example.org/d> <http://example.org/n> "5"^^<http://www.w3.org/2001/XMLSchema#int> .\n',
            "application/n-triples",
        ),
        (
            b'<?xml version="1.0"?>\n<entry xmlns="http://www.w3.org/2005/Atom"><id>x</id></entry>',
            "application/atom+xml",
        ),
    ],
)
def test_basic_signatures(content, expected):
    assert identify_content_types(content)[:1] == [expected]


@needs_basic
@pytest.mark.parametrize(
    "content",
    [
        b"PREFIX dct: <http://purl.org/dc/terms/>\nSELECT ?s WHERE { ?s dct:title ?t }\n",  # SPARQL, no Turtle
        b"{ hello world }\n",
        b"{'a': 1}\n",
        b'var x = {"a": 1};\n',
    ],
)
def test_basic_signatures_counter_checks(content):
    detected = identify_content_types(content)
    assert detected[:1] not in (["text/turtle"], ["application/json"], ["application/ld+json"]), detected


@needs_basic
def test_csl_needs_csl_specific_keys():
    """A JSON object with "type": "dataset" and "id" (e.g. a CKAN API answer) is no CSL-JSON."""
    ckan = b'{"help": "...", "success": true, "result": {"type": "dataset", "id": "abc", "name": "x"}}'
    assert identify_content_types(ckan)[:1] == ["application/json"]
