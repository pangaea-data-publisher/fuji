# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import logging

import yaml
from fuji_server.controllers.fair_check import FAIRCheck
from fuji_server.helper.linked_vocab_helper import LinkedVocabHelper
from fuji_server.models.fair_results import FAIRResults


def assessment_status(route_log_db):
    check = FAIRCheck.__new__(FAIRCheck)
    check.logger, check.route_log_db = logging.getLogger("test_status"), route_log_db
    return check.get_assessment_status()


def test_assessment_status(caplog):
    failed = {"method": "http", "request_url": "https://doi.org/10.1/x", "accept": "text/turtle", "status": 429}
    with caplog.at_level(logging.WARNING, logger="test_status"):
        assert assessment_status([failed | {"status": 200}])["status"] == "complete"
        assert not caplog.messages
        status = assessment_status([failed])
    assert status["status"] == "incomplete"
    assert "too many requests: 1" in status["message"]
    assert status["failed_requests"][0]["url"] == "https://doi.org/10.1/x"
    assert any("incomplete" in message for message in caplog.messages)


def test_result_model():
    """assessment_status is part of the JSON output and of the API description"""
    status = {"status": "complete", "message": "", "failed_requests": []}
    assert FAIRResults(assessment_status=status).to_dict()["assessment_status"] == status
    path = LinkedVocabHelper.fuji_server_dir / "yaml" / "openapi.yaml"
    api = yaml.safe_load(path.read_text(encoding="utf-8"))
    described = api["components"]["schemas"]["FAIRResults"]["properties"]["assessment_status"]["properties"]
    assert set(described) == set(assessment_status([]))
