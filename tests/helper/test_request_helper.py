# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import logging

import pytest

from fuji_server.helper.request_helper import RequestHelper


@pytest.mark.parametrize(
    ("content_type", "expected_type"),
    [
        ("application/xml; charset=utf-8", "application/xml"),
        ("application/vnd.iso19139.metadata+xml; charset=utf-8", "application/vnd.iso19139.metadata+xml"),
        ("text/html; charset=utf-8", "text/html"),
    ],
)
def test_content_type_parameters_are_ignored(content_type, expected_type):
    helper = RequestHelper("https://example.org/metadata", logging.getLogger(__name__))
    helper.metric_id = "FsF-F2-01M"
    helper.response.url = "https://example.org/metadata"
    helper.response.content_type = content_type
    helper.response.content = b'<?xml version="1.0"?><root xmlns="https://example.org/ns"/>'

    assert helper._detect_mime_type() == expected_type
