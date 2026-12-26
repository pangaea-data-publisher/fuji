# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""The /evaluate API end to end, against the local test server (no network): harvesting, assessment
and the summary for the default metrics and for metrics with a suffixed version name."""

import pytest
from github import GithubException
from requests.auth import _basic_auth_str

from fuji_server.harvester.github_harvester import GithubHarvester
from fuji_server.helper.catalogue_helper_datacite import MetaDataCatalogueDataCite
from fuji_server.helper.catalogue_helper_mendeley_data import MetaDataCatalogueMendeleyData
from fuji_server.helper.preprocessor import Preprocessor

EVALUATE_URL = "/fuji/api/v1/evaluate"
HEADERS = {"Authorization": _basic_auth_str("marvel", "wonderwoman")}
SUMMARY_KEYS = {"maturity", "score_earned", "score_percent", "score_total", "status_passed", "status_total"}


@pytest.fixture
def no_re3data_update(monkeypatch):
    """No network: the controller updates the re3data list once a day, FsF-F4 asks external catalogues."""
    monkeypatch.setattr(Preprocessor, "retrieve_datacite_re3repos", classmethod(lambda cls: None))
    for catalogue in (MetaDataCatalogueDataCite, MetaDataCatalogueMendeleyData):
        monkeypatch.setattr(catalogue, "query", lambda self, *args, **kwargs: [])


@pytest.mark.parametrize(
    "metric_version",
    [
        None,  # default metrics
        "metrics_v0.5",
        # suffixed version names: the numeric part is used for comparisons (formerly a TypeError -> 500)
        "metrics_v0.7_software",
        # formerly HTTP 500: core metadata test result written to a test id the metric does not have
        "metrics_v0.7_software_cessda",
    ],
)
def test_evaluate(client, fuji_test_server, no_re3data_update, metric_version):
    payload = {"object_identifier": fuji_test_server.url("full"), "test_debug": True, "use_datacite": False}
    if metric_version:
        payload["metric_version"] = metric_version
    response = client.post(EVALUATE_URL, json=payload, headers=HEADERS)
    assert response.status_code == 200, response.text[:500]
    result = response.json()
    assert set(result["summary"]) == SUMMARY_KEYS
    assert result["results"], "no metric results"
    if metric_version:
        assert result["metric_version"] == metric_version.replace("metrics_v", "")


def test_evaluate_scores_dataset(client, fuji_test_server, no_re3data_update):
    """The record offering everything (embedded, content negotiation, signposting) passes most tests."""
    payload = {"object_identifier": fuji_test_server.url("full"), "test_debug": False, "use_datacite": False}
    response = client.post(EVALUATE_URL, json=payload, headers=HEADERS)
    assert response.status_code == 200
    summary = response.json()["summary"]
    assert summary["score_earned"]["FAIR"] > 0
    # findable: identifier, rich metadata and data links are all offered
    assert summary["status_passed"]["F"] >= 3, summary["status_passed"]


def test_evaluate_requires_identifier(client):
    response = client.post(EVALUATE_URL, json={"test_debug": True}, headers=HEADERS)
    assert response.status_code == 400


def test_evaluate_requires_authorization(client, fuji_test_server, no_re3data_update):
    response = client.post(EVALUATE_URL, json={"object_identifier": fuji_test_server.url("full")})
    assert response.status_code == 401


def test_evaluate_metrics_with_restricted_harvesting_methods(client, fuji_test_server, no_re3data_update):
    """metrics_v0.7_software restricts the harvesting methods: formerly no method was allowed at all
    (enum members were compared with acronyms), nothing was harvested and every metric scored 0."""
    payload = {
        "object_identifier": fuji_test_server.url("full"),
        "test_debug": False,
        "use_datacite": False,
        "metric_version": "metrics_v0.7_software",
    }
    response = client.post(EVALUATE_URL, json=payload, headers=HEADERS)
    assert response.status_code == 200
    results = {r["metric_identifier"]: r for r in response.json()["results"]}
    # descriptive metadata (embedded microdata / signposting) is found
    assert results["FRSM-04-F2"]["test_status"] == "pass"
    assert response.json()["summary"]["score_earned"]["FAIR"] > 0
    # HTML_EMBEDDING in the metrics config: the methods embedded in the landing page, e.g. JSON-LD
    methods = {m["method"] for m in response.json()["harvested_metadata"]}
    assert "json_in_html" in methods, methods
    # cumulative scoring: one passed test (core descriptive metadata) gives its own score, not the total
    frsm04 = results["FRSM-04-F2"]
    assert frsm04["metric_tests"]["FRSM-04-F2-2"]["metric_test_status"] == "pass"
    assert frsm04["metric_tests"]["FRSM-04-F2-3"]["metric_test_status"] == "fail"
    assert frsm04["score"]["earned"] == 1


def test_evaluate_unique_identifier_test_scores(client, fuji_test_server, no_re3data_update):
    """FsF-F1-01MD-2 (data identifier) is not scored: formerly the test result carried the metric's total."""
    payload = {"object_identifier": fuji_test_server.url("full"), "test_debug": False, "use_datacite": False}
    response = client.post(EVALUATE_URL, json=payload, headers=HEADERS)
    assert response.status_code == 200
    metric = next(r for r in response.json()["results"] if r["metric_identifier"] == "FsF-F1-01MD")
    for test in metric["metric_tests"].values():
        assert test["metric_test_score"]["earned"] <= test["metric_test_score"]["total"], test


def test_evaluate_github_api_failure(client, fuji_test_server, no_re3data_update, monkeypatch):
    """A failing GitHub API request (rate limit, no access) formerly ended in HTTP 500."""

    def fail(self):
        raise GithubException(403, {"message": "rate limit exceeded"}, None)

    monkeypatch.setattr(GithubHarvester, "harvest", fail)
    payload = {
        "object_identifier": fuji_test_server.url("full"),
        "use_datacite": False,
        "use_github": True,
        "metric_version": "metrics_v0.7_software",
    }
    response = client.post(EVALUATE_URL, json=payload, headers=HEADERS)
    assert response.status_code == 200, response.text[:500]
