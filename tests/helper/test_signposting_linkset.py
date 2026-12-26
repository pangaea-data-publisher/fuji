# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""SignpostingHelper: a JSON linkset is recognised by its Content-Type or by its content.

A JSON linkset sent as text/plain, application/octet-stream or as application/linkset (the text format) is parsed
as JSON if s-uji identifies its content as JSON (``ResponseData.detected_content_types``). The detected types are
given directly here, so the tests do not depend on s-uji's signatures.
"""

from __future__ import annotations

import logging

import pytest

from fuji_server.helper.request_helper import ResponseData
from fuji_server.helper.signposting_helper import SignpostingHelper

JSON_LINKSET = b'{"linkset": [{"anchor": "https://example.org/", "cite-as": [{"href": "https://doi.org/10.5072/x"}]}]}'
TEXT_LINKSET = b'<https://doi.org/10.5072/x>; rel="cite-as"; anchor="https://example.org/"'
HTML = b"<!DOCTYPE html><html><body>Please log in</body></html>"


def _response(content, content_type, detected, status=200):
    return ResponseData(
        url="https://example.org/linkset",
        status=status,
        content=content,
        content_type=content_type,
        declared_content_type=content_type,
        detected_content_types=detected,
    )


@pytest.mark.parametrize(
    ("content_type", "detected"),
    [
        ("application/linkset+json", ["application/linkset+json"]),
        ("application/linkset+json", []),  # declared as JSON: enough
        ("text/plain", ["application/linkset+json"]),
        ("application/octet-stream", ["application/json"]),
        ("application/linkset", ["application/linkset+json"]),  # the text format declared, JSON sent
    ],
)
def test_json_linkset(content_type, detected):
    data = SignpostingHelper(logger_inst=logging.getLogger(__name__))._linkset_content(
        _response(JSON_LINKSET, content_type, detected)
    )
    assert isinstance(data, dict)
    assert data["linkset"][0]["anchor"] == "https://example.org/"


@pytest.mark.parametrize("detected", [["text/plain"], []])
def test_text_linkset(detected):
    data = SignpostingHelper(logger_inst=logging.getLogger(__name__))._linkset_content(
        _response(TEXT_LINKSET, "application/linkset", detected)
    )
    assert isinstance(data, str)
    assert 'rel="cite-as"' in data


def test_html_page_declared_as_json_linkset():
    helper = SignpostingHelper(logger_inst=logging.getLogger(__name__))
    assert helper._linkset_content(_response(HTML, "application/linkset+json", ["text/html"])) is None


def test_error_response():
    helper = SignpostingHelper(logger_inst=logging.getLogger(__name__))
    assert helper._linkset_content(_response(JSON_LINKSET, "application/linkset+json", [], status=404)) is None
