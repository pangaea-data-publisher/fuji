# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Ontologies and SKOS vocabularies as main entity of an RDF graph (FsF-F2-01M, FsF-R1.3-01M).

owl:Ontology, skos:ConceptScheme and skos:Collection compete for the main entity like schema.org CreativeWorks.
As OWL / SKOS are no metadata standards, the namespaces of the properties of such a main entity (Dublin Core
...) are root evidence; properties of other nodes (the concepts) stay secondary."""

from __future__ import annotations

import logging

import pytest
import rdflib

from fuji_server.helper.metadata_collector import EVIDENCE_ROOT, EVIDENCE_SECONDARY
from fuji_server.helper.metadata_collector_rdf import MetaDataCollectorRdf

DCT = "http://purl.org/dc/terms/"
DCE = "http://purl.org/dc/elements/1.1/"
OWL = "http://www.w3.org/2002/07/owl#"
SKOS = "http://www.w3.org/2004/02/skos/core#"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
DCAT = "http://www.w3.org/ns/dcat#"

PREFIXES = """
@prefix dc:   <http://purl.org/dc/terms/> .
@prefix dce:  <http://purl.org/dc/elements/1.1/> .
@prefix dcat: <http://www.w3.org/ns/dcat#> .
@prefix owl:  <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix sdo:  <https://schema.org/> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix vann: <http://purl.org/vocab/vann/> .
"""

# shortened NERC L22 (SeaVoX Device Catalogue): the collection is described with Dublin Core terms
SKOS_COLLECTION = (
    PREFIXES
    + """
<http://vocab.nerc.ac.uk/collection/L22/current/TOOL0942/> a skos:Concept ;
    dce:identifier "SDN:L22::TOOL0942" ; dc:date "2015-11-03 08:01:23.0" ; dc:identifier "SDN:L22::TOOL0942" ;
    owl:versionInfo "1" ; skos:prefLabel "Ocean Sonics icListen HF hydrophone"@en .
<http://vocab.nerc.ac.uk/collection/L22/current/TOOL1494/> a skos:Concept ;
    dce:identifier "SDN:L22::TOOL1494" ; dc:date "2020-07-17 17:05:41.0" ; dc:identifier "SDN:L22::TOOL1494" ;
    owl:versionInfo "1" ; skos:prefLabel "Valeport miniSVP sound velocity profiler"@en .
<http://vocab.nerc.ac.uk/collection/L22/current/> a skos:Collection ;
    rdfs:comment "Group set up under the joint auspices of SeaDataNet and IOC MarineXML" ;
    dc:alternative "SeaVoX Device Catalogue" ;
    dc:creator "SeaDataNet and MarineXML Vocabulary Content Governance Group" ;
    dc:date "2026-12-12 02:00:01.0" ;
    dc:description "Terms for distinct sampling or measuring devices." ;
    dc:license <https://creativecommons.org/licenses/by/4.0/> ;
    dc:publisher "Natural Environment Research Council" ;
    dc:title "SeaVoX Device Catalogue" ;
    owl:versionInfo "895" ;
    skos:member <http://vocab.nerc.ac.uk/collection/L22/current/TOOL0942/> ,
                <http://vocab.nerc.ac.uk/collection/L22/current/TOOL1494/> .
"""
)

# an ontology with a schema.org WebPage (a CreativeWork by name) next to it
OWL_ONTOLOGY_WITH_WEBPAGE = (
    PREFIXES
    + """
<https://w3id.org/example> a owl:Ontology ;
    dc:title "Example ontology" ; dc:creator "Jane Doe" ; dc:license <https://creativecommons.org/licenses/by/4.0/> ;
    vann:preferredNamespacePrefix "exo" ; owl:versionIRI <https://w3id.org/example/1.0.0> ; owl:versionInfo "1.0.0" .
<https://w3id.org/example/doc> a sdo:WebPage ; sdo:name "Documentation" .
"""
)

SKOS_SCHEME_ONLY_TITLE = (
    PREFIXES
    + """
<https://example.org/scheme> a skos:ConceptScheme ; dc:title "Scheme" ; skos:hasTopConcept <https://example.org/c1> .
<https://example.org/c1> a skos:Concept ; skos:prefLabel "c1"@en ; skos:topConceptOf <https://example.org/scheme> .
"""
)

# DCAT: Dublin Core is the vocabulary used by DCAT, not a standard of its own
DCAT_DATASET = (
    PREFIXES
    + """
<https://example.org/ds> a dcat:Dataset ;
    dc:title "Dataset" ; dc:description "A dataset" ; dc:creator "Jane Doe" ; dc:issued "2020-01-01" .
"""
)


def _collector(turtle):
    graph = rdflib.Graph()
    graph.parse(data=turtle, format="turtle")
    collector = MetaDataCollectorRdf(loggerinst=logging.getLogger(__name__), target_url="https://example.org/")
    metadata = collector.get_metadata_from_graph(graph)
    return collector, graph, metadata


def _evidence(collector):
    return dict(collector.get_standard_evidence())


def test_skos_collection_described_with_dublin_core(caplog):
    with caplog.at_level(logging.INFO, logger=__name__):
        collector, graph, metadata = _collector(SKOS_COLLECTION)
    main_item, _types, _ns = collector.get_main_entity(graph)
    assert str(main_item) == "http://vocab.nerc.ac.uk/collection/L22/current/"
    assert metadata.get("title") == "SeaVoX Device Catalogue"
    # the type of the vocabulary itself, no longer translated into schema:DefinedTermSet
    assert metadata.get("object_type") == SKOS + "Collection"
    assert (
        "FsF-R1.3-01M : Main entity of RDF graph -: http://vocab.nerc.ac.uk/collection/L22/current/ "
        f"(type: ['{SKOS}Collection'], ontology" in caplog.text
    )
    evidence = _evidence(collector)
    assert evidence[DCT] == EVIDENCE_ROOT
    assert evidence[SKOS] == EVIDENCE_ROOT
    # Dublin Core elements only used for the concepts
    assert evidence[DCE] == EVIDENCE_SECONDARY
    # rdf:type is no property of the vocabulary metadata
    assert evidence.get(RDF) != EVIDENCE_ROOT


def test_owl_ontology_competes_with_schema_org_creative_works():
    collector, graph, _metadata = _collector(OWL_ONTOLOGY_WITH_WEBPAGE)
    main_item, _types, _ns = collector.get_main_entity(graph)
    assert str(main_item) == "https://w3id.org/example"
    assert collector.main_entity_is_creative_work
    assert _metadata.get("object_type") == OWL + "Ontology"
    evidence = _evidence(collector)
    assert evidence[OWL] == EVIDENCE_ROOT
    assert evidence[DCT] == EVIDENCE_ROOT
    assert evidence["http://purl.org/vocab/vann/"] == EVIDENCE_ROOT
    # schema.org only used for the documentation page
    assert evidence["https://schema.org/"] == EVIDENCE_SECONDARY


def test_a_single_property_of_the_vocabulary_counts():
    collector, _graph, metadata = _collector(SKOS_SCHEME_ONLY_TITLE)
    assert _evidence(collector)[DCT] == EVIDENCE_ROOT
    assert metadata.get("object_type") == SKOS + "ConceptScheme"


@pytest.mark.parametrize("turtle", [DCAT_DATASET])
def test_properties_of_other_main_entities_stay_secondary(turtle, caplog):
    with caplog.at_level(logging.INFO, logger=__name__):
        collector, _graph, _metadata = _collector(turtle)
    assert f"(type: ['{DCAT}Dataset'])" in caplog.text
    evidence = _evidence(collector)
    assert evidence[DCAT] == EVIDENCE_ROOT
    assert evidence[DCT] == EVIDENCE_SECONDARY
