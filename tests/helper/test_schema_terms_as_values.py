# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""FsF-I2-01M: a schema counts as semantic resource only if a term of it is used as value, not if it gives the
properties and types of the record."""

import logging
from types import SimpleNamespace

import pytest
import rdflib
from lxml import etree

from fuji_server.evaluators.fair_evaluator_semantic_vocabulary import FAIREvaluatorSemanticVocabulary
from fuji_server.helper.linked_vocab_helper import LinkedVocabHelper
from fuji_server.helper.metadata_collector import MetaDataCollector
from fuji_server.helper.metadata_collector_rdf import MetaDataCollectorRdf
from fuji_server.helper.metadata_collector_xml import MetaDataCollectorXML
from fuji_server.helper.preprocessor import Preprocessor

PREFIXES = """
@prefix dcat: <http://www.w3.org/ns/dcat#> .
@prefix dct: <http://purl.org/dc/terms/> .
@prefix spdx: <http://spdx.org/rdf/terms#> .
@prefix bf: <http://id.loc.gov/ontologies/bibframe/> .
@prefix prov: <http://www.w3.org/ns/prov#> .
@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix schema: <http://schema.org/> .
@prefix schemas: <https://schema.org/> .
<http://example.org/d> a dcat:Dataset ;
"""
SPDX = "http://spdx.org/rdf/terms"
BIBFRAME = "http://id.loc.gov/ontologies/bibframe"


def counted_namespaces(turtle):
    collector = MetaDataCollectorRdf(logging.getLogger("test"), "http://example.org/d")
    graph = rdflib.Graph().parse(data=PREFIXES + turtle, format="turtle")
    collector.set_namespaces(graph)
    collector.set_graph_linked_namespaces(graph)
    evaluator = FAIREvaluatorSemanticVocabulary.__new__(FAIREvaluatorSemanticVocabulary)
    evaluator.metric_identifier, evaluator.logger = "FsF-I2-01M", logging.getLogger("test")
    evaluator.fuji = SimpleNamespace(
        LINKED_VOCAB_INDEX=LinkedVocabHelper().linked_vocab_index,
        DEFAULT_NAMESPACES=Preprocessor.getDefaultNamespaces(),
        namespace_uri=collector.getNamespaces(),
        linked_namespace_uri=collector.getLinkedNamespaces(),
    )
    evaluator.setValueNamespaces()
    evaluator.fuji.namespace_uri, _ = evaluator.removeDefaultVocabularies(evaluator.fuji.namespace_uri)
    evaluator.fuji.linked_namespace_uri, _ = evaluator.removeDefaultVocabularies(evaluator.fuji.linked_namespace_uri)
    return set(evaluator.lookupNamespaces()[0])


@pytest.mark.parametrize(
    "turtle, expected",
    [
        ("spdx:checksum [ a spdx:Checksum ; spdx:checksumValue 'abc' ] .", set()),
        ("spdx:checksum [ spdx:algorithm spdx:checksumAlgorithm_sha1 ] .", {SPDX}),
        ("a bf:Work .", set()),
        ("dct:type bf:Dataset .", {BIBFRAME}),
        # the schema itself is given, no term of it
        ("dct:conformsTo <http://spdx.org/rdf/terms#> .", set()),
        # reserved for FsF-R1.2-01M
        ("dct:type prov:Entity .", set()),
        # a publication and a person are related entities
        (
            "dct:references <https://www.ncbi.nlm.nih.gov/pubmed/1> ; dct:creator <https://orcid.org/0000-0002-1825-0097> .",
            set(),
        ),
    ],
)
def test_schema_terms(turtle, expected):
    assert counted_namespaces(turtle) == expected


@pytest.mark.parametrize(
    "turtle",
    [
        "rdfs:subClassOf bf:Work .",
        "rdfs:subPropertyOf bf:title .",
        "rdfs:domain bf:Work ; rdfs:range bf:Work .",
        "owl:equivalentClass bf:Work .",
        "owl:disjointWith bf:Work .",
        "rdfs:domain [ owl:unionOf (bf:Work bf:Instance) ] .",
        "rdfs:subClassOf [ a owl:Restriction ; owl:onProperty bf:title ; owl:someValuesFrom bf:Title ] .",
        "schema:additionalType bf:Work .",
        "schemas:additionalType bf:Work .",
    ],
)
def test_axioms_are_no_values(turtle):
    """An ontology which is built on a schema does not use its terms as values."""
    assert counted_namespaces(turtle) == set()


def test_lists_of_values_count():
    assert counted_namespaces("dct:type (bf:Dataset bf:Text) .") == {BIBFRAME}


def test_cyclic_list():
    assert counted_namespaces("owl:unionOf _:a . _:a rdf:first bf:Work ; rdf:rest _:a .") == set()


def test_vocabularies_count_everywhere():
    for turtle in (
        "rdfs:subClassOf <http://purl.obolibrary.org/obo/ENVO_00000015> .",
        "rdfs:domain [ owl:unionOf (<http://purl.obolibrary.org/obo/ENVO_00000015>) ] .",
        "a <http://purl.obolibrary.org/obo/ENVO_00000015> .",
        "dct:subject <http://purl.obolibrary.org/obo/ENVO_00000015> .",
    ):
        assert any("purl.obolibrary.org/obo" in ns for ns in counted_namespaces(turtle))


def test_schema_location_is_no_value():
    xml = """<r xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:noNamespaceSchemaLocation="http://example.org/x.xsd"
        href="http://example.org/value"><a>http://example.org/text</a></r>"""
    collector = MetaDataCollectorXML(logging.getLogger("test"), "http://example.org/d")
    assert set(collector.getAllURIs(etree.fromstring(xml))) == {"http://example.org/value", "http://example.org/text"}


def test_merge_keeps_values():
    """A namespace used as value in one document stays one if another document uses it as type."""
    merged = {}
    MetaDataCollector.merge_linked_namespaces(merged, {"a": {"as_value": True}, "b": {"as_value": False}})
    MetaDataCollector.merge_linked_namespaces(merged, {"a": {"as_value": False}, "b": {"as_value": True}})
    assert merged == {"a": {"as_value": True}, "b": {"as_value": True}}
