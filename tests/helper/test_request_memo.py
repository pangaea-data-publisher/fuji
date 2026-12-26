# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Request memo of RequestHelper: within one request_context an URL is requested only once per
Accept header (and credentials); a redirect to a target which has been requested already with the
same Accept header takes over that response."""

import asyncio
import collections
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from fuji_server.helper.request_helper import AcceptTypes, RequestHelper, request_context

HITS = collections.Counter()
_LOCK = threading.Lock()


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        accept = self.headers.get("Accept")
        with _LOCK:
            HITS[(self.path, accept, self.headers.get("Authorization"))] += 1
        if self.path == "/pid":
            self.send_response(302)
            self.send_header("Location", "/landing")
            self.end_headers()
            return
        if self.path == "/slow-pid":
            self.send_response(302)
            self.send_header("Location", "/slow-landing")
            self.end_headers()
            return
        if self.path == "/error":
            self.send_response(500)
            self.end_headers()
            return
        if self.path == "/slow-landing":
            time.sleep(0.3)
        body = f"<html><body>{self.path} {accept}</body></html>".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture(scope="module")
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    httpd.daemon_threads = True
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture(autouse=True)
def clear_hits():
    HITS.clear()


def hits(path, accept=AcceptTypes.jsonld.value, auth=None):
    return HITS[(path, accept, auth)]


async def fetch(url, accept=AcceptTypes.jsonld, token=None):
    helper = RequestHelper(url)
    helper.setAcceptType(accept)
    if token:
        helper.setAuthToken(token, "Bearer")
    await helper.content_negotiate("FsF-F2-01M")
    return helper


def run(coro):
    with request_context() as ctx:
        result = asyncio.run(coro)
    return result, ctx


def test_identical_requests_are_sent_once(server):
    async def go():
        return await fetch(server + "/landing"), await fetch(server + "/landing")

    (first, second), _ctx = run(go())
    assert hits("/landing") == 1
    assert first.route_log["deduplicated"] is None
    assert second.route_log["deduplicated"] == {"request_url": server + "/landing", "accept": AcceptTypes.jsonld.value}
    assert second.response.content == first.response.content
    assert second.response.status == 200


def test_pid_redirect_takes_over_landing_response(server):
    async def go():
        await fetch(server + "/landing")
        return await fetch(server + "/pid")

    pid, _ctx = run(go())
    assert hits("/pid") == 1  # the resolver is asked ...
    assert hits("/landing") == 1  # ... but the landing page is not requested again
    assert pid.response.status == 200
    assert pid.response.url == server + "/landing"
    assert pid.response.redirect_list == [server + "/landing"]
    assert pid.response.status_list == [302]
    assert pid.route_log["deduplicated"]["request_url"] == server + "/landing"


def test_landing_after_pid_uses_redirect_target(server):
    async def go():
        pid = await fetch(server + "/pid")
        return pid, await fetch(server + "/landing")

    (pid, landing), _ctx = run(go())
    assert hits("/landing") == 1
    assert pid.response.status_list == [302]
    # the landing page response without the redirect of the PID
    assert landing.response.status == 200
    assert landing.response.redirect_list == []
    assert landing.response.status_list == []
    assert landing.response.url == server + "/landing"
    assert landing.response.content == pid.response.content


def test_concurrent_requests_share_one_response(server):
    async def go():
        return await asyncio.gather(fetch(server + "/slow-pid"), fetch(server + "/slow-landing"))

    (pid, landing), _ctx = run(go())
    assert hits("/slow-landing") == 1
    assert pid.response.status == landing.response.status == 200
    assert pid.response.content == landing.response.content
    assert pid.response.status_list == [302]


def test_different_accept_headers_are_separate_requests(server):
    async def go():
        await fetch(server + "/landing", AcceptTypes.jsonld)
        await fetch(server + "/landing", AcceptTypes.xml)

    run(go())
    assert hits("/landing", AcceptTypes.jsonld.value) == 1
    assert hits("/landing", AcceptTypes.xml.value) == 1


def test_credentials_are_part_of_the_key(server):
    async def go():
        await fetch(server + "/landing")
        return await fetch(server + "/landing", token="secret")

    with_token, _ctx = run(go())
    assert hits("/landing") == 1
    assert hits("/landing", auth="Bearer secret") == 1
    assert with_token.route_log["deduplicated"] is None


def test_errors_are_not_reused(server):
    async def go():
        await fetch(server + "/error")
        return await fetch(server + "/error")

    second, _ctx = run(go())
    assert hits("/error") == 2
    assert second.response.status == 500
    assert second.route_log["deduplicated"] is None


def test_no_memo_outside_a_request_context(server):
    async def go():
        await fetch(server + "/landing")
        await fetch(server + "/landing")

    asyncio.run(go())
    assert hits("/landing") == 2


def test_route_log_records_every_request(server):
    async def go():
        await fetch(server + "/landing")
        await fetch(server + "/pid")

    _result, ctx = run(go())
    assert [e["request_url"] for e in ctx.route_log_db] == [server + "/landing", server + "/pid"]
    assert [bool(e["deduplicated"]) for e in ctx.route_log_db] == [False, True]
