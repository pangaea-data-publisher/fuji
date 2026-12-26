# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Requests without HTTP response get a status of F-UJI, never None (``network_error_status``).

A URLError caused by a timeout or a TLS error has a reason with errno None; this errno was taken as status, so
that e.g. a redirect to a host that does not answer (http://dda.dk/catalogue/349 -> https://www.rigsarkivet.dk/)
ended with a redirect URL but status None. The reason is kept in ``response.error`` for the log.
"""

from __future__ import annotations

import socket
import ssl
import urllib.error

import pytest

from fuji_server.helper.request_helper import (
    STATUS_NETWORK_ERROR,
    STATUS_REQUEST_ERROR,
    STATUS_TIMEOUT,
    STATUS_TLS_ERROR,
    RequestHelper,
    network_error_status,
    status_reason,
)

START_URL = "http://dda.example/catalogue/349"
REDIRECT_URL = "https://www.archive.example/"


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        (TimeoutError("timed out"), STATUS_TIMEOUT),
        (OSError("[Errno None] timed out"), STATUS_TIMEOUT),
        (ssl.SSLError(1, "[SSL: WRONG_VERSION_NUMBER] wrong version number"), STATUS_TLS_ERROR),
        (ssl.SSLCertVerificationError(1, "certificate verify failed"), STATUS_TLS_ERROR),
        (ConnectionRefusedError(111, "Connection refused"), 111),
        (socket.gaierror(-2, "Name or service not known"), -2),
        ("some reason without errno", STATUS_NETWORK_ERROR),
    ],
)
def test_network_error_status(reason, expected):
    assert network_error_status(urllib.error.URLError(reason)) == expected
    if not isinstance(reason, str):
        assert network_error_status(reason) == expected


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (603, "timeout"),
        (605, "TLS error"),
        (900, "network error"),
        (1000, "request error"),
        (-2, "network error, errno -2"),
        (111, None),  # an errno in the range of HTTP status codes is not distinguishable
        (200, None),
        (404, None),
        (None, None),
        ("603", None),
    ],
)
def test_status_reason(status, expected):
    assert status_reason(status) == expected


def _failing_open(reason, redirect_to=REDIRECT_URL, wrap=True):
    """Stand-in for _open_with_tls_fallback: the start URL redirects, the target fails without response
    (wrapped in a URLError as urllib does, or the bare exception e.g. a timeout while reading)."""

    def fake_open(self, opener, https_handler, redirect_handler, request, metric_id):
        if redirect_to:
            redirect_handler.redirect_url = redirect_to
            redirect_handler.redirect_list.append(redirect_to)
            redirect_handler.redirect_status_list.append((redirect_to, 302))
            redirect_handler.status_list.append(302)
        raise urllib.error.URLError(reason) if wrap else reason

    return fake_open


@pytest.mark.parametrize(
    ("reason", "status"),
    [
        (TimeoutError("timed out"), STATUS_TIMEOUT),
        (ssl.SSLError(1, "[SSL: UNSUPPORTED_PROTOCOL] unsupported protocol"), STATUS_TLS_ERROR),
    ],
)
def test_redirect_to_a_host_without_response(monkeypatch, reason, status):
    monkeypatch.setattr(RequestHelper, "_open_with_tls_fallback", _failing_open(reason))
    helper = RequestHelper(START_URL)
    helper._send_request_sync("FsF-F1-02D")
    assert helper.response.status == status
    assert helper.response.redirect_url == REDIRECT_URL
    assert helper.response.error == str(reason)


def test_other_errors_get_a_status(monkeypatch):
    def broken_open(self, *args, **kwargs):
        raise RuntimeError("something unexpected")

    monkeypatch.setattr(RequestHelper, "_open_with_tls_fallback", broken_open)
    helper = RequestHelper(START_URL)
    helper._send_request_sync("FsF-F1-02D")
    assert helper.response.status == STATUS_REQUEST_ERROR
    assert helper.response.error == "something unexpected"


@pytest.mark.parametrize(
    ("reason", "wrap", "status"),
    [
        (TimeoutError("timed out"), True, STATUS_TIMEOUT),
        (TimeoutError("The read operation timed out"), False, STATUS_TIMEOUT),
        (ConnectionResetError(104, "Connection reset by peer"), False, 604),
        (RuntimeError("something unexpected"), False, STATUS_REQUEST_ERROR),
    ],
)
def test_redirects_are_kept_when_the_target_fails(monkeypatch, reason, wrap, status):
    """FsF-F1-02MD-2 recognises a registered PID by the redirect status (3xx) of the PID resolver, also if
    the target of the redirect does not answer."""
    monkeypatch.setattr(RequestHelper, "_open_with_tls_fallback", _failing_open(reason, wrap=wrap))
    helper = RequestHelper(START_URL)
    helper._send_request_sync("FsF-F1-02D")
    assert helper.response.status == status
    assert helper.response.redirect_url == REDIRECT_URL
    assert helper.response.redirect_list == [REDIRECT_URL]
    assert helper.response.redirect_status_list == [(REDIRECT_URL, 302)]
    assert helper.response.status_list == [302]
    assert helper.route_log.get("redirect_url") == REDIRECT_URL


def test_no_redirects_no_lists(monkeypatch):
    monkeypatch.setattr(RequestHelper, "_open_with_tls_fallback", _failing_open(TimeoutError("timed out"), None))
    helper = RequestHelper(START_URL)
    helper._send_request_sync("FsF-F1-02D")
    assert helper.response.status == STATUS_TIMEOUT
    assert helper.response.redirect_url is None
    assert helper.response.status_list == []
