# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import logging

import pytest
import rdflib

from fuji_server.helper.metadata_collector_rdf import MetaDataCollectorRdf

PREFIXES = """
@prefix bibo: <http://purl.org/ontology/bibo/> .
@prefix dcat: <http://www.w3.org/ns/dcat#> .
@prefix dct: <http://purl.org/dc/terms/> .
@prefix foaf: <http://xmlns.com/foaf/0.1/> .
@prefix prism: <http://prismstandard.org/namespaces/basic/2.1/> .
@prefix ex: <http://example.org/> .
"""
PERSONS = """
ex:p1 a foaf:Person ; foaf:name "T. Meyyappan" ; foaf:givenName "T." ; foaf:familyName "Meyyappan" .
ex:p2 a foaf:Person ; foaf:name "R. Mahesh" ; foaf:givenName "R." ; foaf:familyName "Mahesh" .
"""
# as delivered by Crossref (content negotiation of a DOI): the article has no rdf:type
CROSSREF = """ex:article dct:title "Title" ; dct:creator ex:p1, ex:p2 ; bibo:doi "10.1/x" ; prism:doi "10.1/x" ."""


def evidence(turtle, input_doi=None):
    """main entity, {namespace: level} of the standard evidence"""
    graph = rdflib.ConjunctiveGraph()
    graph.parse(data=PREFIXES + PERSONS + turtle, format="turtle")
    collector = MetaDataCollectorRdf.__new__(MetaDataCollectorRdf)
    collector.logger = logging.getLogger("test_rdf")
    collector._main_entity_cache = (None, None)
    collector.input_doi = MetaDataCollectorRdf.normalized_doi(input_doi)
    collector.jsonld_context_root, collector.jsonld_context_terms = [], []
    found = []
    collector.add_standard_evidence = lambda uris, level: found.extend((str(uri), level) for uri in uris)
    collector.set_rdf_standard_evidence(graph, {})
    return str(collector.get_main_entity(graph)[0]).rsplit("/", 1)[-1], {uri for uri, _level in found}


def test_untyped_article():
    """The article is the main entity, not one of its authors. Its properties tell the metadata standards."""
    main, standards = evidence(CROSSREF)
    assert main == "article"
    assert standards == {
        "http://purl.org/dc/terms/",
        "http://purl.org/ontology/bibo/",
        "http://prismstandard.org/namespaces/basic/2.1/",
    }


@pytest.mark.parametrize(
    "turtle, expected",
    [
        # a typed creative work wins
        ("""ex:data a dcat:Dataset ; dct:creator ex:p1, ex:p2 . ex:other dct:creator ex:p1 ; dct:title "x" .""", "data"),
        # a typed entity which nothing refers to may be the main entity itself
        ("""ex:x a ex:Experiment ; dct:creator ex:p1, ex:p2 ; dct:title "x" ; dct:date "2013" ; dct:type "y" .
         ex:other dct:creator ex:p1 .""", "x"),
        # a document about a person
        ("""ex:doc foaf:primaryTopic ex:p1 . ex:p1 foaf:knows ex:p2 ; foaf:nick "x" .""", "p1"),
    ],
)  # fmt: skip
def test_typed_entities(turtle, expected):
    main, standards = evidence(turtle)
    assert main == expected
    assert "http://purl.org/ontology/bibo/" not in standards


DOI_AND_DATASET = """<http://dx.doi.org/10.1109/ICPRIME.2013.1> dct:title "Title" ; dct:references ex:data .
ex:data a dcat:Dataset ; dct:title "Data" ; dct:date "2013" ; dct:creator ex:p1, ex:p2 ."""


@pytest.mark.parametrize(
    "input_id, expected",
    [
        ("10.1109/icprime.2013.1", "ICPRIME.2013.1"),
        ("https://doi.org/10.1109/ICPRIME.2013.1", "ICPRIME.2013.1"),
        ("doi:10.1109/ICPRIME.2013.1", "ICPRIME.2013.1"),
        # the DOI in the graph was not the input
        ("10.1109/other", "data"),
        ("https://ieeexplore.ieee.org/document/1/", "data"),
        ("https://example.org/doi/10.1109/ICPRIME.2013.1", "data"),
    ],
)
def test_input_doi(input_id, expected):
    """The entity with the DOI given as input is the main entity, upper and lower case make no difference."""
    assert evidence(DOI_AND_DATASET, input_id)[0] == expected


def test_input_doi_without_description():
    """An entity without title is only a reference"""
    turtle = DOI_AND_DATASET.replace('dct:title "Title" ; ', "")
    assert evidence(turtle, "10.1109/ICPRIME.2013.1")[0] == "data"
