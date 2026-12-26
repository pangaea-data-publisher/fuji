# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import logging
from types import SimpleNamespace

import pytest

from fuji_server.evaluators.fair_evaluator_community_metadata import FAIREvaluatorCommunityMetadata
from fuji_server.helper.metadata_helper import MetadataHelper, build_standards_matcher, standard_catalogues

BOTH = ["rd-alliance.org", "fairsharing.org"]


def standard(name, *identifiers, field=("sciences",)):
    namespace = f"http://example.org/{name}/"
    return {
        "title": name,
        "acronym": name,
        "field_of_science": list(field),
        "identifier": [{"type": "local", "value": i} for i in identifiers]
        + [{"type": "namespace", "value": namespace}],
        "urls": [namespace],
    }


STANDARDS = {
    "rda": standard("rda", "msc:m1"),
    "fairsharing": standard("fairsharing", "fuji:m54", "https://doi.org/10.25504/FAIRsharing.pwk71v"),
    "own": standard("own", "fuji:m99"),
    "unknown": standard("unknown", "msc:m2", field=()),
}


def run(names, sources=BOTH, version=0.8):
    evaluator = FAIREvaluatorCommunityMetadata.__new__(FAIREvaluatorCommunityMetadata)
    helper = MetadataHelper.__new__(MetadataHelper)
    helper.COMMUNITY_METADATA_STANDARDS, helper.standards_matcher = STANDARDS, build_standards_matcher(STANDARDS)
    evaluator.metadata_helper, evaluator.logger = helper, logging.getLogger("test_r13")
    evaluator.metric_identifier = "FsF-R1.3-01M"
    required = {"field_of_science": ["generic"]} | ({"source": sources} if sources else {})
    test = SimpleNamespace(metric_test_requirements=[{"required": required}], metric_test_maturity_config=1)
    evaluator.metric_tests = {"FsF-R1.3-01M-3": test}
    evaluator.fuji = SimpleNamespace(metric_helper=SimpleNamespace(get_metric_version=lambda: version), LOG_SUCCESS=25)
    evaluator.score, evaluator.valid_metadata_standards = SimpleNamespace(earned=0), []
    evaluator.isTestDefined = lambda test: True
    evaluator.getTestConfigScore = lambda test: 1
    evaluator.setMetricTestResults = lambda *args: None
    evaluator.found_metadata_standards = [
        evaluator.get_metadata_standards_info(f"http://example.org/{name}/", "ns") for name in names
    ]
    return evaluator.testMultidisciplinarybutCommunityEndorsedMetadataDetected()


@pytest.mark.parametrize(
    "names, sources, passed",
    [
        (["rda"], BOTH, True),
        (["fairsharing"], BOTH, True),
        (["fairsharing"], ["rd-alliance.org"], False),
        (["own"], BOTH, False),
        (["own", "rda"], BOTH, True),
        (["own"], None, True),  # no catalogue required by the metrics file
    ],
)
def test_required_catalogue(names, sources, passed):
    assert run(names, sources) is passed


def test_older_metrics_unchanged():
    assert run(["own"], version=0.5) is True


def test_log_names_the_catalogue(caplog):
    with caplog.at_level(logging.INFO, logger="test_r13"):
        run(["rda", "fairsharing", "own", "unknown"])
    log = "\n".join(caplog.messages)
    assert "(listed in RDA Metadata Standards Catalog) -: via ns: rda" in log
    assert "(listed in FAIRsharing) -: via ns: fairsharing" in log
    assert "(not listed in a catalogue) -: via ns: own" in log
    assert "without field of science, not counted -: via ns: unknown" in log
    assert "RDA listed" not in log


def test_standard_catalogues():
    identifiers = [
        {"type": "local", "value": "msc:m13"},
        {"type": "registry", "value": "https://fairsharing.org/4660"},
        {"type": "local", "value": "fuji:m1"},
        {"type": "homepage", "value": "https://www.rd-alliance.org/"},
    ]
    assert standard_catalogues(identifiers) == {
        "rd-alliance.org": "https://rdamsc.bath.ac.uk/msc/m13",
        "fairsharing.org": "https://fairsharing.org/4660",
    }
    assert standard_catalogues(None) == {}
