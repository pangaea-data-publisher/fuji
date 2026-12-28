# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""FsF-I2-01M: metadata schemas and databases of the ontology registries are no semantic resources."""

import asyncio
import logging
import re
from types import SimpleNamespace

import pytest

import yaml
from fuji_server.evaluators.fair_evaluator_semantic_vocabulary import FAIREvaluatorSemanticVocabulary
from fuji_server.helper.linked_vocab_helper import LinkedVocabHelper, LinkedVocabIndex
from fuji_server.helper.namespace_matcher import normalize
from fuji_server.helper.preprocessor import Preprocessor
from fuji_server.models.fair_result_common_score import FAIRResultCommonScore

EXCLUDED = [
    "http://www.w3.org/ns/prov#",
    "http://purl.org/pav/",
    "http://www.isotc211.org/2005/gmd",
    "http://purl.org/ontology/bibo/",
    "http://en.wikipedia.org/wiki/",
    "https://en.wikipedia.org/wiki/",
    "http://dbpedia.org/page/",
    "https://registry.identifiers.org/registry/",
    "https://pubmed.ncbi.nlm.nih.gov/",
    "https://www.kaggle.com/",
    "http://www.ncbi.nlm.nih.gov/pubmed/",
    "https://clinicaltrials.gov/ct2/show/",
    "https://pypi.org/project/",
    "http://spdx.org/rdf/terms#",  # schema, counts only if used as value
]
VOCABULARIES = [
    "http://purl.obolibrary.org/obo/",
    "http://vocab.nerc.ac.uk/collection/L05/current/",
    "https://pubchem.ncbi.nlm.nih.gov/compound/",
    "http://id.nlm.nih.gov/mesh/",
    "http://purl.org/spar/datacite/",
    "http://purl.org/spar/fabio/",
    "http://www.w3.org/ns/dqv#",
    "http://rdaregistry.info/Elements/c/",
    "http://eurovoc.europa.eu",
    "http://publications.europa.eu/resource/authority/data-theme",
    "http://publications.europa.eu/resource/authority/country",
    "http://sws.geonames.org",
    "https://spdx.org/licenses/",
    "http://publications.europa.eu/resource/authority/licence",
    # controlled lists which describe the record
    "http://publications.europa.eu/resource/authority/language",
    "http://publications.europa.eu/resource/authority/file-type",
    "http://id.loc.gov/vocabulary/iso639-2",
    "https://www.iana.org/assignments/media-types",
    # catalogues of taxa and substances
    "https://www.catalogueoflife.org/data/taxon",
    "https://www.uniprot.org/uniprotkb",
    "https://lpsn.dsmz.de/species/escherichia-coli",
    "http://marineregions.org/mrgid",
    # vocabularies on hosts of ignored_hosts.txt
    "https://doi.org/10.29172",
    "https://vocabulary.raid.org/contributor.role.id",
]


@pytest.fixture(scope="module")
def helper():
    return LinkedVocabHelper()


@pytest.mark.parametrize("namespace", EXCLUDED)
def test_excluded(helper, namespace):
    assert helper.get_linked_vocab_by_iri(namespace, isnamespaceIRI=True)  # still known, e.g. for FsF-R1.2/R1.3
    assert helper.get_linked_vocab_by_iri(namespace, isnamespaceIRI=True, vocabularies_only=True) is None


@pytest.mark.parametrize("namespace", VOCABULARIES)
def test_vocabularies_count(helper, namespace):
    assert helper.get_linked_vocab_by_iri(namespace, isnamespaceIRI=True, vocabularies_only=True)


@pytest.mark.parametrize(
    "iri, expected",
    [
        ("https://www.geonames.org/3177808", True),  # from https://www.geonames.org/3177808/crispiano.html
        ("https://www.geonames.org", True),
        ("https://www.geonames.org/about", False),  # no GeoNames id
        ("https://gitlab.com/group/project", False),
        ("https://goo.gl", False),
    ],
)
def test_ids_below_bare_host(helper, iri, expected):
    """http://dati.comune.crispiano.ta.it/dataset/94aaa75c-3fec-4aee-8850-bb842f252d31"""
    assert bool(helper.get_linked_vocab_by_iri(iri, isnamespaceIRI=True, vocabularies_only=True)) is expected


@pytest.mark.parametrize(
    "iri",
    [
        "http://sws.geonames.org/3177808/",
        "https://sws.geonames.org/3177808/about.rdf",
        "https://www.geonames.org/3177808/crispiano.html",
        "http://eurovoc.europa.eu/1837",
        "http://publications.europa.eu/resource/authority/data-theme/AGRI",
    ],
)
def test_eu_and_geonames_terms(helper, iri):
    assert helper.get_linked_vocab_by_iri(iri, vocabularies_only=True)


@pytest.mark.parametrize(
    "iri, expected",
    [
        ("https://doi.org/10.29172/7c8a2b1e-0000-4b1f-9f0a-000000000000", True),  # PhySH
        ("https://doi.org/10.1351/goldbook.A00001", True),
        ("https://doi.org/10.1594/PANGAEA.744818", False),
        ("https://orcid.org/0000-0002-1825-0097", False),
        ("http://hdl.handle.net/10273/ABC", False),
        ("http://www.worldcat.org/oclc/1", False),
        ("http://bio2rdf.org/go:0008150", False),
        ("http://bio2rdf.org/wormbase_vocabulary:Gene", False),
        ("https://github.com/w3c/vsso-core#x", True),
        ("https://github.com/pangaea-data-publisher/fuji", False),
    ],
)
def test_ignored_hosts(helper, iri, expected):
    assert bool(helper.get_linked_vocab_by_iri(iri)) is expected


def test_exceptions_of_ignored_hosts():
    """Every exception is on an ignored host and used by a registry entry."""
    hosts, exceptions = LinkedVocabHelper.load_ignored_hosts()
    registered = [normalize(ns) for ns in LinkedVocabHelper().linked_vocab_index.namespaces]
    for exception in exceptions:
        assert any(exception.split("/")[0].endswith(host) for host in hosts), exception
    unused = [e for e in exceptions if not any(ns.startswith(e) for ns in registered)]
    assert not unused


def test_list_is_in_registries(helper):
    """Every listed namespace exists in a registry (no typos, no outdated lines) and is listed once."""
    listed = [normalize(ns) for ns in LinkedVocabHelper.load_non_vocabularies()]
    assert len(listed) == len(set(listed))
    assert not set(listed) - {normalize(ns) for ns in helper.linked_vocab_index.namespaces}


def test_namespaces_for_other_metrics_unchanged():
    assert "http://www.w3.org/ns/prov#" in Preprocessor.getLinkedVocabs()


@pytest.mark.parametrize(
    "namespaces, linked, expected",
    [
        (["http://www.w3.org/ns/prov#"], {"https://registry.identifiers.org/registry/": {}}, False),
        (["http://www.w3.org/ns/prov#"], {"https://spdx.org/licenses/": {}}, True),
        (["http://www.w3.org/ns/prov#"], {"http://purl.obolibrary.org/obo/": {}}, True),
    ],
)
def test_evaluator(helper, namespaces, linked, expected):
    evaluator = FAIREvaluatorSemanticVocabulary.__new__(FAIREvaluatorSemanticVocabulary)
    evaluator.metric_identifier = "FsF-I2-01M"
    evaluator.logger = logging.getLogger("test")
    evaluator.fuji = SimpleNamespace(
        LINKED_VOCAB_INDEX=helper.linked_vocab_index,
        namespace_uri=namespaces,
        linked_namespace_uri=linked,
        LOG_SUCCESS=25,
    )
    evaluator.score = SimpleNamespace(earned=0)
    evaluator.outputs, evaluator.knownnamespaceuris = [], []
    evaluator.isTestDefined = lambda test: True
    evaluator.getTestConfigScore = lambda test: 1
    evaluator.getTestConfigMaturity = lambda test: 1
    evaluator.setMetricTestResults = lambda *args: None
    evaluator.setCommunityRequirements = lambda: False
    assert evaluator.testKnownSemanticResourcesUsed() is expected
    assert not set(evaluator.knownnamespaceuris) & {
        "http://www.w3.org/ns/prov#",
        "https://registry.identifiers.org/registry/",
    }


def test_reasons():
    """Every excluded namespace has a reason for the log, given by the '# [reason]' comments of the list."""
    reasons = LinkedVocabHelper.load_non_vocabularies()
    assert LinkedVocabIndex.DEFAULT_REASON not in reasons.values()
    assert reasons["http://www.isotc211.org/2005/gmd"].startswith("metadata schema")
    assert "FsF-R1.2-01M" in reasons["http://www.w3.org/ns/prov#"]
    assert reasons["https://www.kaggle.com/"].startswith("database")
    assert reasons["http://www.ncbi.nlm.nih.gov/pubmed/"].startswith("publication")


ISO_NAMESPACES = [
    "http://www.w3.org/2001/XMLSchema-instance",
    "http://schema.org",
    "http://schema.org/",
    "http://www.isotc211.org/2005/gmx",
    "http://www.isotc211.org/2005/gmd",
    "http://www.w3.org/1999/xlink",
]
NERC = "http://vocab.nerc.ac.uk/collection/P01/current"


def evaluator_for(helper, namespaces, linked, metric_file):
    """The evaluator with the tests of a real metric file"""
    path = LinkedVocabHelper.fuji_server_dir / "yaml" / metric_file
    metrics = yaml.safe_load(path.read_text(encoding="utf-8"))["metrics"]
    metric = next(m for m in metrics if m["metric_identifier"] == "FsF-I2-01M")
    tests = {test["metric_test_identifier"]: test for test in metric["metric_tests"]}
    evaluator = FAIREvaluatorSemanticVocabulary.__new__(FAIREvaluatorSemanticVocabulary)
    evaluator.metric_identifier, evaluator.metric_number, evaluator.metric_name = "FsF-I2-01M", 14, "test"
    evaluator.logger = logging.getLogger("test_i2")
    version = float(re.search(r"v(\d\.\d)", metric_file)[1])
    evaluator.fuji = SimpleNamespace(
        LINKED_VOCAB_INDEX=helper.linked_vocab_index,
        DEFAULT_NAMESPACES=Preprocessor.getDefaultNamespaces(),
        namespace_uri=list(namespaces),
        linked_namespace_uri=dict.fromkeys(linked),
        metric_helper=SimpleNamespace(get_metric_version=lambda: version),
        LOG_SUCCESS=25,
    )
    evaluator.score = FAIRResultCommonScore(earned=0, total=metric["total_score"])
    evaluator.maturity, evaluator.metric_tests = 0, {}
    evaluator.outputs, evaluator.knownnamespaceuris, evaluator.passed = [], [], []
    evaluator.isTestDefined = lambda test: test in tests
    evaluator.getTestConfigScore = lambda test: tests[test]["metric_test_score"]
    evaluator.getTestConfigMaturity = lambda test: tests[test]["metric_test_maturity"]
    evaluator.setMetricTestResults = lambda test, score, status: evaluator.passed.append(test[-1])
    evaluator.setCommunityRequirements = lambda: False
    return evaluator


COMMON, SCHEMA, UNKNOWN = "http://schema.org/", "http://www.isotc211.org/2005/gmd", "https://sib-swiss.github.io"


@pytest.mark.parametrize(
    "metric_file, namespaces, linked, passed, earned, maturity",
    [
        ("metrics_v0.8.yaml", [COMMON, UNKNOWN], [], "", 0, 0),
        ("metrics_v0.8.yaml", [COMMON, SCHEMA], [], "1", 1, 1),
        ("metrics_v0.8.yaml", [COMMON], [SCHEMA], "1", 1, 1),
        ("metrics_v0.8.yaml", [COMMON, "http://purl.org/ontology/bibo/"], [], "1", 1, 1),
        ("metrics_v0.8.yaml", [COMMON, SCHEMA, NERC], [], "12", 2, 3),
        ("metrics_v0.8.yaml", [COMMON], [NERC], "12", 2, 3),
        ("metrics_v0.8.yaml", [], [], "", 0, 0),
        # metric version 0.5: any namespace passes test 1, which has no score
        ("metrics_v0.5.yaml", [COMMON], [], "", 0, 0),
        ("metrics_v0.5.yaml", [COMMON, UNKNOWN], [], "1", 0, 1),
        ("metrics_v0.5.yaml", [COMMON, NERC], [], "12", 1, 3),
    ],
)
def test_both_tests(helper, metric_file, namespaces, linked, passed, earned, maturity):
    evaluator = evaluator_for(helper, namespaces, linked, metric_file)
    result = asyncio.run(evaluator.evaluate())
    assert ("".join(evaluator.passed), result.score.earned, result.maturity) == (passed, earned, maturity)
    assert result.test_status == ("pass" if passed else "fail")
    assert result.score.earned <= result.score.total


@pytest.mark.parametrize("namespaces, earned", [(ISO_NAMESPACES, 1), ([*ISO_NAMESPACES, NERC], 2), ([], 0)])
def test_log_gives_reasons(helper, caplog, namespaces, earned):
    """Every namespace is in exactly one message, which says why it counts or does not count."""
    linked = ["http://www.isotc211.org/2005/gmd"] if namespaces else []
    evaluator = evaluator_for(helper, namespaces, linked, "metrics_v0.8.yaml")
    with caplog.at_level(logging.INFO, logger="test_i2"):
        assert asyncio.run(evaluator.evaluate()).score.earned == earned
    for namespace, text in [
        ("http://www.w3.org/2001/XMLSchema-instance", "Ignored, common namespaces"),
        ("http://schema.org", "Ignored, common namespaces"),
        ("http://www.isotc211.org/2005/gmd", "no semantic resource (metadata schema"),
        ("http://www.w3.org/1999/xlink", "not listed in a vocabulary registry"),
        (NERC, "Registered vocabularies found"),
    ]:
        found = [m for m in caplog.messages for _ in range(m.count(f"'{namespace}'") + m.count(f"({namespace})"))]
        assert len(found) == (namespace in namespaces), namespace
        assert all(text in message for message in found)
    assert any("NO " in message for message in caplog.messages) is (earned < 2)
