# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Collectors: which content type a response is parsed as.

``MetaDataCollector.parsing_content_type()`` takes the declared type (Content-Type header) unless it is generic
or contradicts the content; then the detected type (s-uji, ``ResponseData.detected_content_types``) decides.
The detected types are given directly here, so these tests do not depend on s-uji's signatures.
"""

from __future__ import annotations

import asyncio
import logging

import pytest
import rdflib

from fuji_server.helper.metadata_collector import MetaDataCollector, MetadataOfferingMethods, MetadataSources
from fuji_server.helper.metadata_collector_ore_atom import MetaDataCollectorOreAtom
from fuji_server.helper.metadata_collector_rdf import MetaDataCollectorRdf
from fuji_server.helper.metadata_collector_xml import MetaDataCollectorXML
from fuji_server.helper.request_helper import ResponseData

LOGGER = logging.getLogger(__name__)
URL = "https://example.org/metadata"
TITLE = "F-UJI Test Dataset"

JSONLD = (
    b'{"@context": {"@vocab": "http://schema.org/"}, "@id": "https://example.org/d", "@type": "Dataset", '
    b'"name": "F-UJI Test Dataset", "description": "Test"}'
)
TURTLE = (
    b"@prefix dcat: <http://www.w3.org/ns/dcat#> .\n@prefix dct: <http://purl.org/dc/terms/> .\n"
    b'<https://example.org/d> a dcat:Dataset ; dct:title "F-UJI Test Dataset" ; dct:description "Test" .\n'
)
RDF_XML = (
    b'<?xml version="1.0"?>\n<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
    b'xmlns:dcat="http://www.w3.org/ns/dcat#" xmlns:dct="http://purl.org/dc/terms/">'
    b'<dcat:Dataset rdf:about="https://example.org/d"><dct:title>F-UJI Test Dataset</dct:title></dcat:Dataset>'
    b"</rdf:RDF>"
)
DATACITE_XML = (
    b'<?xml version="1.0"?><resource xmlns="http://datacite.org/schema/kernel-4">'
    b'<identifier identifierType="DOI">10.5072/fuji-test</identifier>'
    b"<titles><title>F-UJI Test Dataset</title></titles></resource>"
)
HTML = b"<!DOCTYPE html><html><head><title>Error</title></head><body>Internal Server Error</body></html>"


def _response(content: bytes, declared: str | None, detected: list[str], content_type: str | None = None):
    """ResponseData as the RequestHelper builds it; content_type: the type used so far (default: declared)."""
    return ResponseData(
        url=URL,
        status=200,
        headers={"Content-Type": declared} if declared else {},
        content=content,
        content_type=content_type or declared,
        content_size=len(content),
        declared_content_type=declared,
        detected_content_types=detected,
    )


def _collector(response):
    collector = MetaDataCollector(logger=LOGGER)
    collector.response = response
    return collector


def _serve(collector, response):
    """The collector's request() returns the given response (no HTTP)."""

    async def request(url, *args, **kwargs):
        collector.response = response
        return response

    collector.request = request


# --------------------------------------------------------------------------- parsing_content_type
@pytest.mark.parametrize(
    ("declared", "detected", "expected"),
    [
        # generic declared types are refined by the content
        ("application/xml", ["application/rdf+xml"], "application/rdf+xml"),
        ("text/plain", ["application/ld+json"], "application/ld+json"),
        ("application/octet-stream", ["text/turtle"], "text/turtle"),
        ("application/json", ["application/ld+json"], "application/ld+json"),
        (None, ["application/xml"], "application/xml"),
        # a contradicting declared type is overruled
        ("application/rdf+xml", ["text/html"], "text/html"),
        ("application/json", ["text/html"], "text/html"),
        # a specific declared type of the same family is kept
        ("application/rdf+xml", ["application/xml"], "application/rdf+xml"),
        ("application/ld+json", ["application/json"], "application/ld+json"),
        ("text/turtle", ["application/n-triples"], "text/turtle"),
        # a detected type without family (plain text) never overrules
        ("text/turtle", ["text/plain"], "text/turtle"),
        # nothing detected: the declared type
        ("application/vnd.datacite.datacite+xml", [], "application/vnd.datacite.datacite+xml"),
    ],
)
def test_parsing_content_type(declared, detected, expected):
    assert _collector(_response(b"x", declared, detected)).parsing_content_type() == expected


def test_parsing_content_type_falls_back_to_the_former_content_type():
    """Without a usable detected type the type guessed so far counts (e.g. text/plain + .ttl URL -> text/ttl)."""
    response = _response(b"x", "text/plain", [], content_type="text/ttl")
    assert _collector(response).parsing_content_type() == "text/ttl"


def test_parsing_content_type_without_response():
    assert MetaDataCollector(logger=LOGGER).parsing_content_type() is None


# --------------------------------------------------------------------------- RDF collector
def _parse_rdf(response, pref_mime_type=None, source=MetadataSources.RDF_TYPED_LINKS):
    collector = MetaDataCollectorRdf(
        loggerinst=LOGGER, target_url=URL, source=source, pref_mime_type=pref_mime_type, response=response
    )
    _source, metadata = asyncio.run(collector.parse_metadata())
    return collector, metadata


def test_rdf_jsonld_sent_as_text_plain():
    _, metadata = _parse_rdf(_response(JSONLD, "text/plain", ["application/ld+json"]))
    assert metadata.get("title") == TITLE


def test_rdf_rdfxml_sent_as_application_xml():
    _, metadata = _parse_rdf(_response(RDF_XML, "application/xml", ["application/rdf+xml"]))
    assert metadata.get("title") == TITLE


def test_rdf_the_response_decides_not_the_type_of_the_link():
    """The typed link announced JSON-LD, the server sends Turtle (correctly declared): parsed as Turtle."""
    _, metadata = _parse_rdf(_response(TURTLE, "text/turtle", ["text/turtle"]), "application/ld+json")
    assert metadata.get("title") == TITLE


def test_rdf_type_of_the_link_decides_if_the_response_tells_nothing():
    _, metadata = _parse_rdf(_response(JSONLD, "text/plain", ["text/plain"]), "application/ld+json")
    assert metadata.get("title") == TITLE


def test_rdf_html_error_page_is_skipped():
    _, metadata = _parse_rdf(_response(HTML, "application/rdf+xml", ["text/html"]))
    assert not metadata


def test_rdf_preloaded_response_is_not_requested_again():
    response = _response(TURTLE, "text/turtle", ["text/turtle"])
    collector = MetaDataCollectorRdf(loggerinst=LOGGER, target_url=URL, response=response)

    async def no_request(*args, **kwargs):  # pragma: no cover - must not be called
        raise AssertionError("the preloaded response must be used")

    collector.request = no_request
    asyncio.run(collector.parse_metadata())
    assert collector.response is response


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        # url, identifier or sameAs of a blank node is reported
        (
            '{"@type": "DataCatalog", "name": "Cat", "url": "https://example.org/catalog"}',
            "https://example.org/catalog",
        ),
        ('{"@id": "https://example.org/catalog", "@type": "DataCatalog"}', "https://example.org/catalog"),
        ('"F-UJI Test Catalog"', "F-UJI Test Catalog"),
        # name only, or an identifier which is itself a blank node: the blank node counts (FsF-I3-01M)
        ('{"@type": "DataCatalog", "name": "data.icos-cp.eu"}', rdflib.term.BNode),
        (
            '{"@type": "DataCatalog", "identifier": {"@type": "PropertyValue", "propertyID": "DOI", "value": "10.5072/x"}}',
            rdflib.term.BNode,
        ),
    ],
)
def test_related_resource_target(value, expected):
    """Every typed relation with a value is a related resource, whatever the value is."""
    jsonld = (
        '{"@context": {"@vocab": "http://schema.org/"}, "@id": "https://example.org/d", "@type": "Dataset", '
        f'"name": "x", "includedInDataCatalog": {value}}}'
    )
    graph = rdflib.ConjunctiveGraph()
    graph.parse(data=jsonld, format="json-ld")
    node = graph.value(rdflib.URIRef("https://example.org/d"), rdflib.URIRef("http://schema.org/includedInDataCatalog"))
    target = MetaDataCollectorRdf._related_resource_target(graph, node)
    if expected is rdflib.term.BNode:
        assert target == str(node) and isinstance(node, rdflib.term.BNode)
    else:
        assert target == expected


# --------------------------------------------------------------------------- XML collector
def _parse_xml(response, link_type=MetadataOfferingMethods.TYPED_LINKS):
    collector = MetaDataCollectorXML(loggerinst=LOGGER, target_url=URL, link_type=link_type)
    _serve(collector, response)
    _source, metadata = asyncio.run(collector.parse_metadata())
    return collector, metadata


def test_xml_sent_as_text_plain_is_parsed():
    collector, metadata = _parse_xml(_response(DATACITE_XML, "text/plain", ["application/xml"]))
    assert collector.is_xml
    assert metadata.get("title") in (TITLE, [TITLE])


def test_xml_rdfxml_is_marked_for_the_rdf_collector():
    """RDF/XML found behind a link announcing XML: not parsed as XML, marked for the hand-over."""
    collector, metadata = _parse_xml(_response(RDF_XML, "application/xml", ["application/rdf+xml"]))
    assert collector.is_rdf_xml
    assert not collector.is_xml
    assert not metadata


def test_xml_html_page_is_not_parsed():
    collector, metadata = _parse_xml(_response(HTML, "application/xml", ["text/html"]))
    assert not collector.is_xml
    assert not metadata


# --------------------------------------------------------------------------- ORE collector
def test_ore_only_xml_is_passed_to_feedparser(monkeypatch):
    collector = MetaDataCollectorOreAtom(loggerinst=LOGGER, target_url=URL)
    _serve(collector, _response(HTML, "application/atom+xml", ["text/html"]))

    calls = []  # recorded, not raised: the collector catches exceptions of feedparser
    monkeypatch.setattr(
        "fuji_server.helper.metadata_collector_ore_atom.feedparser.parse", lambda *args, **kwargs: calls.append(args)
    )
    _source, metadata = asyncio.run(collector.parse_metadata())
    assert calls == [], "an HTML page must not be parsed as Atom"
    assert metadata == {}
