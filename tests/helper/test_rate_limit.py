# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""HTTP 429, parallel requests to the same host and assessment_status, with a local server"""

import asyncio
import email.utils
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from fuji_server.harvester.data_harvester import DataHarvester
from fuji_server.helper import request_helper
from fuji_server.helper.request_helper import RequestHelper, incomplete_requests, request_context, retry_after_seconds


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, handler):
        super().__init__(("127.0.0.1", 0), handler)
        self.lock = threading.Lock()
        self.running = self.max_running = self.requests = 0
        self.failures = 0  # number of requests answered with 429
        self.delay = 0.05
        self.missing_bytes = 0  # announced but never sent
        self.retry_after = None
        self.only_one = False  # 429 for every second parallel request, like Crossref


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        server = self.server
        with server.lock:
            server.requests += 1
            server.running += 1
            server.max_running = max(server.max_running, server.running)
            limited = server.requests <= server.failures or (server.only_one and server.running > 1)
        time.sleep(server.delay)
        with server.lock:
            server.running -= 1
        self.send_response(429 if limited else 200)
        if limited and server.retry_after is not None:
            self.send_header("Retry-After", server.retry_after)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(2 + server.missing_bytes))
        self.end_headers()
        self.wfile.write(b"ok")
        if server.missing_bytes:
            self.wfile.flush()
            time.sleep(1)

    def log_message(self, *args):
        pass


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv("no_proxy", "*")
    monkeypatch.setattr(request_helper, "RATE_LIMIT_DEFAULT_WAIT", 0.05)
    monkeypatch.setattr(request_helper, "_host_pauses", {})
    server = Server(Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def request(server, number=1):
    """Status of parallel requests and the route log of the assessment"""

    async def run():
        helpers = [
            RequestHelper(f"http://127.0.0.1:{server.server_port}/{i}", logging.getLogger("test_429"))
            for i in range(number)
        ]
        await asyncio.gather(*(asyncio.to_thread(h._request_content_sync, "FsF-F2-01M") for h in helpers))
        return [h.response.status for h in helpers]

    with request_context() as ctx:
        return asyncio.run(run()), ctx.route_log_db


def test_retry_until_success(server):
    server.failures = 2
    status, log = request(server)
    assert status == [200]
    assert server.requests == 3
    assert log[0]["rate_limit_retries"] == 2
    assert incomplete_requests(log) == []


def test_giving_up(server):
    server.failures = 100
    status, log = request(server)
    assert status == [429]
    assert server.requests == 1 + request_helper.RATE_LIMIT_RETRIES
    failed = incomplete_requests(log)
    assert [(f["status"], f["reason"]) for f in failed] == [(429, "too many requests")]


def test_retry_after_header(server):
    server.failures, server.retry_after = 1, "1"
    start = time.monotonic()
    assert request(server)[0] == [200]
    assert time.monotonic() - start >= 1


def test_total_wait_is_limited(server, monkeypatch):
    monkeypatch.setattr(request_helper, "RATE_LIMIT_MAX_WAIT", 0.3)
    monkeypatch.setattr(request_helper, "RATE_LIMIT_MAX_TOTAL_WAIT", 0.4)
    server.failures, server.retry_after = 100, "3600"
    start = time.monotonic()
    assert request(server)[0] == [429]
    assert time.monotonic() - start < 3
    assert server.requests == 2


def test_parallel_requests_are_limited(server):
    assert request(server, 6)[0] == [200] * 6
    assert server.max_running <= request_helper.MAX_PARALLEL_REQUESTS_PER_HOST


def test_doi_requests_one_after_another(server, monkeypatch):
    """A host which allows one concurrent request only: no 429 at all"""
    monkeypatch.setattr(request_helper, "SEQUENTIAL_HOSTS", frozenset({"127.0.0.1", "doi.org"}))
    server.only_one = True
    status, log = request(server, 5)
    assert status == [200] * 5
    assert server.max_running == 1
    assert not any(entry["rate_limit_retry"] for entry in log)


def test_retry_after_seconds():
    assert retry_after_seconds("7") == 7
    assert retry_after_seconds(None) is None
    assert retry_after_seconds("soon") is None
    assert 50 < retry_after_seconds(email.utils.formatdate(time.time() + 60, usegmt=True)) <= 60
    assert retry_after_seconds(email.utils.formatdate(time.time() - 60, usegmt=True)) == 0


def test_incomplete_requests():
    def entry(url, status, **other):
        return {"method": "http", "request_url": url, "accept": "*/*", "status": status, **other}

    log = [
        entry("a", 429),
        entry("a", 200),  # successful later on
        entry("b", 404),
        entry("c", 503),
        entry("d", request_helper.STATUS_TIMEOUT),
        entry("e", 200, read_timeout=True),
        entry("f", 406),
    ]
    assert [(f["url"], f["reason"]) for f in incomplete_requests(log)] == [
        ("c", "server unavailable"),
        ("d", "timeout"),
        ("e", "timeout"),
    ]
    assert incomplete_requests([]) == []


def download(server, timeout=10):
    """Route log of an assessment which downloads one data file"""
    harvester = DataHarvester(
        [{"url": f"http://127.0.0.1:{server.server_port}/data.txt"}], logging.getLogger("test_429"), metrics=[]
    )
    harvester.timeout = timeout
    with request_context() as ctx:
        asyncio.run(harvester.retrieve_all_data_async())
    return ctx.route_log_db


def test_download_is_logged(server):
    log = download(server)
    assert [(entry["status"], entry["initiator"]) for entry in log] == [(200, "data_harvester")]
    assert incomplete_requests(log) == []


def test_download_429(server):
    server.failures = 100
    assert [f["reason"] for f in incomplete_requests(download(server))] == ["too many requests"]


def test_download_timeout(server):
    server.delay = 1
    assert [f["reason"] for f in incomplete_requests(download(server, timeout=0.2))] == ["timeout"]


def test_download_timeout_while_reading(server):
    server.missing_bytes = 10
    assert [f["reason"] for f in incomplete_requests(download(server, timeout=0.2))] == ["timeout"]
