# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Log message for an input URL that could not be resolved (``MetadataHarvester.log_landing_page_state``):
input URL and redirect target separated, status with its meaning and the reason of the failed request."""

from __future__ import annotations

import logging
from types import SimpleNamespace

from fuji_server.harvester.metadata_harvester import LandingPageState, MetadataHarvester
from fuji_server.helper.request_helper import ResponseData

LOGGER = logging.getLogger(__name__)


def _harvester(state):
    harvester = MetadataHarvester.__new__(MetadataHarvester)
    harvester.logger = LOGGER
    harvester.ch = SimpleNamespace(get_metric=lambda name: {"pid": "FsF-F1-02D"}.get(name, "FsF-F2-01M"))
    harvester.landing_page_state = state
    return harvester


def _log(response, input_url, caplog):
    harvester = _harvester(None)
    harvester.landing_page_state = harvester.classify_landing_response(response)
    assert harvester.landing_page_state is LandingPageState.ERROR
    with caplog.at_level(logging.INFO, logger=__name__):
        harvester.log_landing_page_state(response, input_url)
    return caplog.text


def test_redirect_to_a_host_without_response(caplog):
    response = ResponseData(
        status=603, redirect_url="https://www.rigsarkivet.dk/", error="timed out", headers=None, url=None
    )
    text = _log(response, "http://dda.dk/catalogue/349", caplog)
    assert (
        "FsF-F2-01M : Resource inaccessible, could not resolve input URL -: "
        "http://dda.dk/catalogue/349 -> https://www.rigsarkivet.dk/, status -: 603 (timeout: timed out)"
    ) in text


def test_no_redirect_no_reason(caplog):
    response = ResponseData(status=404, redirect_url="https://example.org/missing", headers=None, url=None)
    text = _log(response, "https://example.org/missing", caplog)
    assert text.rstrip().endswith("could not resolve input URL -: https://example.org/missing, status -: 404")


def test_missing_status_is_still_reported(caplog):
    response = ResponseData(status=None, redirect_url=None, headers=None, url=None)
    text = _log(response, "https://example.org/x", caplog)
    assert "could not resolve input URL -: https://example.org/x, status -: None" in text
