# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import email.utils
import gzip
import http.client
import http.cookiejar
import mimetypes
import os
import random
import re
import ssl
import sys
import threading
import time
import urllib
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from http.client import IncompleteRead

import rdflib
from is_antibot import is_antibot

from fuji_server.helper.browser_manager import BrowserManager
from fuji_server.helper.mime_helper import identify_content_types, identify_mime, is_content_type_conflict
from fuji_server.helper.preprocessor import Preprocessor

# Dedicated thread pool for blocking HTTP requests (urllib).
# Keeps slow servers from occupying asyncio's default executor, which is shared with
# asyncio.to_thread() calls elsewhere (parsing, ...).
HTTP_MAX_WORKERS = int(os.environ.get("FUJI_HTTP_MAX_WORKERS", "32"))
# Upper bound in seconds for reading one response body. urllib's timeout=10 applies per
# socket operation only, so a server trickling data could otherwise keep a thread busy for minutes.
HTTP_BODY_READ_DEADLINE = float(os.environ.get("FUJI_HTTP_BODY_READ_DEADLINE", "30"))
_HTTP_READ_CHUNK = 64 * 1024
# request memo: how long a request waits for an identical request (same URL, Accept, credentials)
# which is already running, before it sends its own
REQUEST_MEMO_WAIT = float(os.environ.get("FUJI_REQUEST_MEMO_WAIT", "60"))
# HTTP 429: retries after the time given by Retry-After (seconds or date), without the header after a growing time
# starting with the default; a random part keeps parallel requests from coming back at the same moment
RATE_LIMIT_MAX_WAIT = float(os.environ.get("FUJI_RATE_LIMIT_MAX_WAIT", "10"))  # seconds, limit of one wait
RATE_LIMIT_MAX_TOTAL_WAIT = float(os.environ.get("FUJI_RATE_LIMIT_MAX_TOTAL_WAIT", "20"))  # of all waits of a request
RATE_LIMIT_RETRIES = int(os.environ.get("FUJI_RATE_LIMIT_RETRIES", "3"))
RATE_LIMIT_DEFAULT_WAIT = 2.0
# Parallel requests of one assessment to the same host. DOIs one after another: Crossref allows only one
# concurrent request per client (public pool, since December 2025)
MAX_PARALLEL_REQUESTS_PER_HOST = int(os.environ.get("FUJI_MAX_PARALLEL_REQUESTS_PER_HOST", "2"))
SEQUENTIAL_HOSTS = frozenset({"doi.org", "dx.doi.org", "www.doi.org"})
# a request which does not get its turn within this time is sent nevertheless
HOST_SLOT_MAX_WAIT = float(os.environ.get("FUJI_HOST_SLOT_MAX_WAIT", "20"))
# HTTP 403 without anti-bot protection: retry once with a browser-like User-Agent.
# Disable for strict assessments - a host blocking non-browser clients is then reported, not worked around.
ALLOW_USER_AGENT_RETRY = os.environ.get("FUJI_ALLOW_USER_AGENT_RETRY", "true").strip().lower() not in (
    "0",
    "false",
    "no",
    "off",
)
# Headless browser rendering (render_page)
RENDER_GOTO_TIMEOUT = float(os.environ.get("FUJI_RENDER_TIMEOUT", "15"))  # seconds, Playwright default would be 30
RENDER_NETWORKIDLE_TIMEOUT = 3  # seconds
RENDER_CLOSE_TIMEOUT = 5  # seconds, for page.content() and closing page/context
_http_executor = ThreadPoolExecutor(max_workers=HTTP_MAX_WORKERS, thread_name_prefix="fuji-http")


# Per-assessment request context (content cache + route log).
# Set once where an assessment starts; every RequestHelper created inside that
# assessment (same thread / asyncio task, incl. tasks and asyncio.to_thread calls
# started from it) picks it up without knowing the F-UJI instance.
_request_context = contextvars.ContextVar("fuji_request_context", default=None)


class RequestContext:
    def __init__(self, cache: dict | None = None, route_log_db: list | None = None):
        self.cache = cache if cache is not None else {}
        self.route_log_db = route_log_db if route_log_db is not None else []
        # hostnames which may receive the auth token of this assessment:
        # None = not restricted (token goes to the host of the requested URL),
        # set  = restricted to these hosts (see restrict_auth_hosts / allow_auth_host)
        self.auth_hosts = None
        # documents retrieved during this assessment, used to infer the origin of later requests:
        # list of (final url, Link header, body bytes) - bodies are references, not copies
        self.documents = []
        # request memo: (URL, Accept, Authorization, max size) -> _MemoEntry, see RequestHelper._request_content_sync
        self.request_memo = {}
        self.memo_lock = threading.Lock()
        self._host_slots = {}  # host -> semaphore, see host_slot()

    def host_slot(self, host):
        """Semaphore which limits the parallel requests of this assessment to a host"""
        host = "doi.org" if host in SEQUENTIAL_HOSTS else host
        with self.memo_lock:
            if host not in self._host_slots:
                number = 1 if host in SEQUENTIAL_HOSTS else max(1, MAX_PARALLEL_REQUESTS_PER_HOST)
                self._host_slots[host] = threading.BoundedSemaphore(number)
            return self._host_slots[host]


# host -> time (monotonic) until which no request should be sent after a 429, shared by all assessments
_host_pauses = {}
_host_pauses_lock = threading.Lock()


def pause_host(host, seconds):
    """No request to this host for some seconds"""
    if not host:
        return
    now = time.monotonic()
    with _host_pauses_lock:
        for other in [h for h, until in _host_pauses.items() if until <= now]:
            del _host_pauses[other]
        _host_pauses[host] = max(_host_pauses.get(host, 0), now + min(seconds, RATE_LIMIT_MAX_WAIT))


def host_pause(host):
    """Remaining seconds of a pause"""
    with _host_pauses_lock:
        return max(0.0, _host_pauses.get(host, 0) - time.monotonic())


def retry_after_seconds(value):
    """Retry-After header (seconds or HTTP date) in seconds, None if missing or invalid"""
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        pass
    try:
        date = email.utils.parsedate_to_datetime(value)
        return max(0.0, date.timestamp() - time.time())
    except (TypeError, ValueError):
        return None


class _MemoEntry:
    """One request of the request memo. The request which created the entry ("owner") completes it with a
    snapshot of its response; identical requests wait for it instead of sending their own.
    An alias entry stands for an intermediate redirect target of the owner's request (e.g. the landing page
    a PID redirects to): it is completed with the part of the response from that target onward."""

    def __init__(self, request_url, accept, primary=None, chain_offset=0):
        self.request_url = request_url
        self.accept = accept
        self.event = threading.Event()
        self.snapshot = None  # dict, None: no reusable response (error, timeout ...)
        self.primary = primary  # alias: the entry of the request that passes through this target
        self.chain_offset = chain_offset  # alias: number of redirects up to and including this target
        self.aliases = []
        self.waiting_for = None  # primary entry this entry's request is currently waiting for

    def complete(self, snapshot):
        self.snapshot = snapshot
        self.event.set()
        for alias in self.aliases:
            alias_snapshot = None
            if snapshot:
                # the redirects may have changed after the alias was created (e.g. by a retry)
                passed = (snapshot.get("redirect_list") or [])[alias.chain_offset - 1 : alias.chain_offset]
                if [str(u).split("#")[0] for u in passed] == [alias.request_url]:
                    alias_snapshot = _cut_snapshot(snapshot, alias.chain_offset)
            alias.complete(alias_snapshot)


class _MemoHit(BaseException):
    """Raised in the redirect handler when the redirect target has already been (or is being) requested
    with the same Accept header; BaseException, so that no 'except Exception' in between swallows it."""

    def __init__(self, snapshot):
        super().__init__()
        self.snapshot = snapshot


def _cut_snapshot(snapshot, offset):
    """Snapshot of the part of a response from its offset-th redirect target onward."""
    cut = dict(snapshot)
    for key in ("redirect_list", "redirect_status_list", "status_list"):
        cut[key] = list(snapshot.get(key) or [])[offset:]
    cut["redirect_url"] = cut["redirect_list"][-1] if cut["redirect_list"] else snapshot.get("url")
    cut["request_url"] = (
        (snapshot.get("redirect_list") or [None])[offset - 1] if offset else snapshot.get("request_url")
    )
    return cut


def _memo_key(url, accept, auth, max_size):
    return (str(url).split("#")[0], accept, auth, max_size)


@contextlib.contextmanager
def request_context(cache: dict | None = None, route_log_db: list | None = None):
    """Usage:
    with request_context() as ctx:
        await fair_check.run_assessment()   # or sync code
    ctx.route_log_db -> all requests of this assessment
    """
    ctx = RequestContext(cache, route_log_db)
    token = _request_context.set(ctx)
    try:
        yield ctx
    finally:
        _request_context.reset(token)


def get_request_context():
    return _request_context.get()


def restrict_auth_hosts():
    """From now on the auth token is only sent to hosts registered with allow_auth_host()
    (none yet) within the current request_context."""
    ctx = _request_context.get()
    if ctx is not None and ctx.auth_hosts is None:
        ctx.auth_hosts = set()


def allow_auth_host(url_or_host):
    """Allow sending the auth token to this host for the rest of the current request_context."""
    ctx = _request_context.get()
    if ctx is None or not url_or_host:
        return
    host = _hostname(url_or_host) if "://" in str(url_or_host) else str(url_or_host).lower()
    if host:
        restrict_auth_hosts()
        ctx.auth_hosts.add(host)


_THIS_FILE = os.path.normcase(os.path.abspath(__file__))


def find_initiator(skip=0):
    """Return 'module.Qualname:line' of the first caller outside this module, or None.
    skip: number of further callers outside this module to pass over - for helpers which only
    forward a request on behalf of their caller (e.g. MetaDataCollector.request uses skip=1).
    If the chain runs into the asyncio event loop first (e.g. asyncio.create_task(helper.content_negotiate())),
    the real initiator is not on the stack anymore -> None instead of a misleading frame."""
    try:
        frame = sys._getframe(1)
    except Exception:
        return None
    while frame is not None:
        code = frame.f_code
        module = frame.f_globals.get("__name__", "")
        if module == "asyncio" or module.startswith("asyncio."):
            return None
        if os.path.normcase(os.path.abspath(code.co_filename)) != _THIS_FILE:
            if skip <= 0:
                qualname = getattr(code, "co_qualname", code.co_name)  # co_qualname: Python >= 3.11
                return f"{module}.{qualname}:{frame.f_lineno}"
            skip -= 1
        frame = frame.f_back
    return None


_find_initiator = find_initiator  # former name


def _hostname(url):
    try:
        return (urllib.parse.urlsplit(str(url)).hostname or "").lower()
    except Exception:
        return ""


class FUJIHTTPRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, auth_header=None, auth_hosts=None):
        """auth_header: value of the Authorization header (None: no credentials)
        auth_hosts: hostnames allowed to receive it; None: only the host of the original request"""
        super().__init__()
        self.redirect_list = []
        self.redirect_url = None
        self.redirect_status_list = []
        self.status_list = []
        self.auth_header = auth_header
        self.auth_hosts = auth_hosts
        self.on_redirect = None  # callback(new_request, fp, new_url), see RequestHelper._memo_on_redirect

    def redirect_request(self, req, fp, code, msg, hdrs, newurl):
        self.redirect_url = newurl
        self.redirect_list.append(newurl)
        self.redirect_status_list.append((newurl, code))
        self.status_list.append(code)
        new_req = super().redirect_request(req, fp, code, msg, hdrs, newurl)
        if new_req is not None and self.auth_header:
            # urllib copies all headers to the redirected request, including Authorization.
            # Credentials only go to allowed hosts and never over a downgraded (https -> http) connection;
            # a redirect from e.g. doi.org to an allowed repository host gets them added.
            if self._auth_allowed(req, newurl):
                new_req.add_header("Authorization", self.auth_header)
            else:
                new_req.remove_header("Authorization")
        if new_req is not None and self.on_redirect is not None:
            # request memo: may raise _MemoHit if the target has been requested already
            self.on_redirect(new_req, fp, newurl)
        return new_req

    def _auth_allowed(self, req, new_url):
        old = urllib.parse.urlsplit(req.full_url)
        new = urllib.parse.urlsplit(new_url)
        if old.scheme == "https" and new.scheme != "https":
            return False
        if self.auth_hosts is None:
            # no allowed hosts known: keep the token only on the host it was sent to
            same_host = (old.hostname or "").lower() == (new.hostname or "").lower()
            return same_host and req.has_header("Authorization")
        return (new.hostname or "").lower() in self.auth_hosts


class FUJIHTTPSHandler(urllib.request.HTTPSHandler):
    """HTTPS handler that verifies certificates by default; verification can be switched off
    for a retry, so that servers with broken TLS setups can still be assessed."""

    def __init__(self):
        super().__init__()
        self.verify = True
        self._verified_context = ssl.create_default_context()
        self._unverified_context = ssl._create_unverified_context()
        try:
            self._unverified_context.set_ciphers("DEFAULT@SECLEVEL=0")
        except ssl.SSLError:
            pass

    def https_open(self, req):
        context = self._verified_context if self.verify else self._unverified_context
        return self.do_open(http.client.HTTPSConnection, req, context=context)


def _is_tls_error(exc):
    if isinstance(exc, ssl.SSLError):
        return True
    return isinstance(exc, urllib.error.URLError) and isinstance(getattr(exc, "reason", None), ssl.SSLError)


class AcceptTypes(Enum):
    # TODO: this seems to be quite error prone..
    datacite_json = "application/vnd.datacite.datacite+json"
    datacite_xml = "application/vnd.datacite.datacite+xml"
    csl_json = "application/vnd.citationstyles.csl+json"
    schemaorg = "application/vnd.schemaorg.ld+json, application/ld+json"
    html = "text/html, application/xhtml+xml"
    html_xml = "text/html, application/xhtml+xml, application/xml;q=0.5, text/xml;q=0.5, application/rdf+xml;q=0.5"
    xml = "application/xml, text/xml;q=0.5"
    # linkset = 'application/linkset+json, application/json, application/linkset'  <-- causes bug #329
    linkset = "application/linkset, application/linkset+json"
    json = "application/json, text/json;q=0.5"
    jsonld = "application/ld+json"
    atom = "application/atom+xml"
    rdfjson = "application/rdf+json"
    nt = "text/n3, application/n-triples"
    rdfxml = "application/rdf+xml, text/rdf;q=0.5, application/xml;q=0.1, text/xml;q=0.1"
    turtle = "text/ttl, text/turtle, application/turtle, application/x-turtle;q=0.6, text/n3;q=0.3, text/rdf+n3;q=0.3, application/rdf+n3;q=0.3"
    rdf = "text/turtle, application/turtle, application/x-turtle;q=0.8, application/rdf+xml, text/n3;q=0.9, text/rdf+n3;q=0.9,application/ld+json"
    default = "text/html, */*"

    @staticmethod
    def list():
        al = list(map(lambda c: c.value.split(","), AcceptTypes))
        return list(set([item.strip().split(";", 1)[0] for sublist in al for item in sublist]))


_HEADER_CHARSET_RE = re.compile(r"""charset\s*=\s*["']?([A-Za-z0-9_.:-]+)""", re.I)
_XML_ENCODING_RE = re.compile(rb"""^\s*<\?xml[^>]*encoding\s*=\s*["']([A-Za-z0-9_.:-]+)""")
_META_CHARSET_RE = re.compile(rb"""<meta[^>]+charset\s*=\s*["']?\s*([A-Za-z0-9_.:-]+)""", re.I)


def decode_content(content, content_type_header=None):
    """Decode a response body to str: charset of the Content-Type header, XML declaration or
    HTML meta tag, then UTF-8 - the first one which decodes without errors. Fallback: cp1252
    (superset of Latin-1) with replacement characters. str is returned unchanged."""
    if content is None or isinstance(content, str):
        return content
    candidates = []
    m = _HEADER_CHARSET_RE.search(str(content_type_header or ""))
    if m:
        candidates.append(m[1])
    head = content[:4096]
    for regex in (_XML_ENCODING_RE, _META_CHARSET_RE):
        m = regex.search(head)
        if m:
            candidates.append(m[1].decode("ascii", errors="ignore"))
    candidates.append("utf-8")
    for encoding in dict.fromkeys(c.lower() for c in candidates):
        if encoding in ("utf-8", "utf8"):
            encoding = "utf-8-sig"  # drops a BOM
        try:
            return content.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return content.decode("cp1252", errors="replace")


# status codes of F-UJI for requests that got no HTTP response, and their meaning
STATUS_CONNECTION_FAILED = 601
STATUS_REMOTE_DISCONNECTED = 602
STATUS_TIMEOUT = 603
STATUS_CONNECTION_RESET = 604
STATUS_TLS_ERROR = 605
STATUS_NETWORK_ERROR = 900
STATUS_REQUEST_ERROR = 1000
NO_RESPONSE_STATUS_REASONS = {
    STATUS_CONNECTION_FAILED: "connection failed",
    STATUS_REMOTE_DISCONNECTED: "remote disconnected",
    STATUS_TIMEOUT: "timeout",
    STATUS_CONNECTION_RESET: "connection reset",
    STATUS_TLS_ERROR: "TLS error",
    STATUS_NETWORK_ERROR: "network error",
    STATUS_REQUEST_ERROR: "request error",
}


# failures which may be gone when the assessment is repeated -> reason in incomplete_requests()
TEMPORARY_FAILURES = {
    429: "too many requests",
    408: "timeout",
    STATUS_TIMEOUT: "timeout",
    502: "server unavailable",
    503: "server unavailable",
    504: "server unavailable",
}


def incomplete_requests(route_log_db):
    """Requests of a route log which failed temporarily and were not successful later on:
    [{"url", "accept", "status", "reason"}]"""
    last = {}
    for entry in route_log_db or []:
        if entry.get("method") == "http":
            last[(entry.get("request_url"), entry.get("accept"))] = entry
    return [
        {
            "url": url,
            "accept": accept,
            "status": entry.get("status"),
            "reason": TEMPORARY_FAILURES.get(entry.get("status")) or "timeout",
        }
        for (url, accept), entry in last.items()
        if entry.get("status") in TEMPORARY_FAILURES or entry.get("read_timeout")
    ]


def network_error_status(exc):
    """Status for a request that failed without HTTP response (URLError or its reason), never None:
    timeout 603, TLS error 605, else the errno of the reason (e.g. -2 name not resolved, 111 connection
    refused) or 900. The errno of a timeout or TLS error is None."""
    reason = getattr(exc, "reason", exc)
    if isinstance(reason, TimeoutError) or "timed out" in str(reason):
        return STATUS_TIMEOUT
    if isinstance(reason, ssl.SSLError):
        return STATUS_TLS_ERROR
    errno = getattr(reason, "errno", None)
    if isinstance(errno, int):
        return errno
    return STATUS_NETWORK_ERROR


def status_reason(status):
    """Meaning of a status of F-UJI without HTTP response (601 ... 1000, errno), None for HTTP status codes
    and a missing status."""
    if not isinstance(status, int):
        return None
    if status in NO_RESPONSE_STATUS_REASONS:
        return NO_RESPONSE_STATUS_REASONS[status]
    if status < 100:
        return f"network error, errno {status}"
    return None


@dataclass
class ResponseData:
    """Result of a request. content is the body as received (bytes, gzip decompressed, possibly
    truncated) - not changed in any other way, decoding and parsing is up to the caller (see text)."""

    url: str | None = None  # final URL after redirects
    status: int | None = 0
    headers: dict = field(default_factory=dict)  # response headers (http.client.HTTPMessage)
    content: bytes | None = None
    # content types (see mime_helper): content_type is the type used so far (header, else guessed from URL or
    # content), declared_content_type the header only, detected_content_types what the content itself shows
    content_type: str | None = None  # identified mime type without parameters (unchanged behaviour)
    declared_content_type: str | None = None  # Content-Type header without parameters, None if missing
    detected_content_types: list = field(default_factory=list)  # [type of the content, types of enclosed files]
    content_type_conflict: bool = False  # declared type contradicts the detected one (other syntax family)
    content_size: int = 0
    truncated: bool = False
    redirect_url: str | None = None
    redirect_list: list = field(default_factory=list)
    redirect_status_list: list = field(default_factory=list)
    status_list: list = field(default_factory=list)
    error: str | None = None  # reason of a request without HTTP response (timeout, TLS error ...)

    @property
    def headers_dict(self):
        """headers as dict. Repeated headers (e.g. several Link headers) are joined with ", "
        (RFC 9110) - dict(HTTPMessage) and HTTPMessage.get() only return the first one."""
        if not self.headers:
            return {}
        if not hasattr(self.headers, "get_all"):
            return dict(self.headers)
        result = {}
        names = {}  # header names are case insensitive, the first spelling is kept
        for name in self.headers.keys():
            key = names.setdefault(name.lower(), name)
            if key not in result:
                result[key] = ", ".join(str(v) for v in (self.headers.get_all(name) or []))
        return result

    @property
    def text(self):
        """content decoded to str (see decode_content), None without content"""
        header_ct = self.headers.get("Content-Type") if self.headers else None
        return decode_content(self.content, header_ct)


class RequestHelper:
    rdf_type_dict = {
        "xml": "application/xml",
        "json-ld": "application/ld+json",
        "turtle": "text/ttl",
        "rdfa": "application/xhtml+xml",
        "n3": "text/rdf+n3",
        "nt": "application/n-triples",
        "nquads": "application/n-quads",
        "trix": "text/xml",
    }

    def __init__(self, url, logInst: object | None = None, origin=None):
        self.user_agent = "F-UJI/4.0 (+https://github.com/pangaea-data-publisher/fuji)"
        self.browser_like_user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; F-UJI)"
        self.logger = logInst if logInst else Preprocessor.logger
        self.response = ResponseData()
        self.request_url = url.split("#")[0]
        self.redirect_url = None
        self.redirect_list = []
        self.accept_type = AcceptTypes.default.value
        # maximum size which will be downloaded and analysed by F-UJU
        self.max_content_size = Preprocessor.max_content_size
        # per-assessment content cache, key: (final URL, Content-Type header w/o params),
        # and request log, both taken from the active request_context();
        # outside of a request_context: no caching / no logging
        ctx = _request_context.get()
        self.checked_content = ctx.cache if ctx is not None else None
        self.route_log_db = ctx.route_log_db if ctx is not None else None
        self._cache_key = None
        self._from_cache = False
        self.metric_id = ""
        self.authtoken = None
        self.tokentype = None
        self.origin = origin
        self.route_log = self._new_route_log()
        self._held_slot = None  # semaphore of the host while a request is running

    def _new_route_log(self, initiator=None, metric_id=None):
        # one log entry per request (a helper may be reused for several Accept types)
        return {
            "request_url": self.request_url,
            "datetime_start": datetime.now().isoformat(timespec="seconds"),
            "antibot": None,  # None = not checked, True/False = result of the check
            "antibot_provider": None,
            "antibot_detection": None,
            "origin": self.origin,
            "origin_source": "explicit" if self.origin else None,
            "metric_id": metric_id or None,
            "initiator": initiator,
            "method": "http",
            "accept": None,
            "status": None,
            "from_cache": False,
            "deduplicated": None,  # response of an identical request taken over: {"request_url", "accept"}
            "duration_s": None,
            "read_timeout": False,
            "user_agent_retry": False,
            "user_agent_retry_success": None,
            "rate_limit_retry": False,
            "rate_limit_retries": 0,
            "auth_sent": False,
            "render_timeout": False,
            "tls_verified": None,
            "tls_error": None,
            "parse_error": None,
            "declared_content_type": None,
            "detected_content_types": [],
            "content_type_conflict": False,
        }

    def _origin_needles(self):
        """Byte strings that indicate request_url is referenced in a document."""
        url = self.request_url
        variants = {url, url.replace("&", "&amp;"), url.replace("/", "\\/")}  # HTML entity / escaped JSON
        parsed = urllib.parse.urlsplit(url)
        relative = parsed.path + (("?" + parsed.query) if parsed.query else "")
        return [v.encode("utf-8", errors="ignore") for v in variants], parsed.netloc, relative

    def _infer_origin(self):
        """Find the earliest document of this assessment that references request_url
        (in its body or its Link header). Returns the document's URL or None."""
        ctx = _request_context.get()
        if ctx is None or not ctx.documents:
            return None
        try:
            needles, host, relative = self._origin_needles()
            rel_needles = []
            if len(relative) > 1:  # do not match a bare "/"
                rel_needles = [f'"{relative}"'.encode(), f"'{relative}'".encode(), f"<{relative}>".encode()]
            for doc_url, link_header, body in list(ctx.documents):
                if not doc_url or doc_url == self.request_url:
                    continue
                link_header = link_header or ""
                if self.request_url in link_header:
                    return doc_url
                same_host = urllib.parse.urlsplit(doc_url).netloc == host
                if same_host and rel_needles and f"<{relative}>" in link_header:
                    return doc_url
                if isinstance(body, str):
                    body = body.encode("utf-8", errors="ignore")
                if not body:
                    continue
                if any(n in body for n in needles):
                    return doc_url
                if same_host and any(n in body for n in rel_needles):
                    return doc_url
        except Exception as e:
            self.logger.debug(f"{self.metric_id} : origin inference failed ({e})")
        return None

    def _set_origin(self, route_log):
        if self.origin:
            return
        inferred = self._infer_origin()
        if inferred:
            route_log["origin"] = inferred
            route_log["origin_source"] = "inferred"

    @staticmethod
    def _register_document(url, link_header, body):
        ctx = _request_context.get()
        if ctx is not None and body:
            ctx.documents.append((str(url) if url else None, link_header, body))

    def setAuthToken(self, authtoken, tokentype, allowed_hosts=None):
        """allowed_hosts: hostnames which may receive the token. Default: the hosts registered with
        allow_auth_host() in the current request_context, or - without any - the host of request_url."""
        if isinstance(authtoken, str):
            self.authtoken = authtoken
        if tokentype in ["Bearer", "Basic"]:
            self.tokentype = tokentype
        if allowed_hosts:
            self.auth_allowed_hosts = {str(h).lower() for h in allowed_hosts}

    def _auth_hosts(self):
        """Hosts allowed to receive the token; None means: only the host of request_url."""
        if getattr(self, "auth_allowed_hosts", None):
            return self.auth_allowed_hosts
        ctx = _request_context.get()
        if ctx is not None and ctx.auth_hosts is not None:
            return set(ctx.auth_hosts)
        return None

    def _auth_header(self):
        if self.authtoken and self.tokentype:
            return self.tokentype + " " + self.authtoken
        return None

    def setAcceptType(self, accepttype):
        if not isinstance(accepttype, AcceptTypes):
            raise TypeError("type must be an instance of AcceptTypes enum")
        self.accept_type = accepttype.value

    def addAcceptType(self, mime_type):
        self.accept_type = mime_type + "," + self.accept_type

    async def request_content(self, metric_id="", ignore_html=True, check_antibot=False, _initiator=None):
        # must run before the first await, while the caller's frame is still on the stack
        self.route_log = self._new_route_log(_initiator or _find_initiator(), metric_id)
        self._set_origin(self.route_log)
        loop = asyncio.get_running_loop()
        # run_in_executor does not propagate contextvars by itself (unlike asyncio.to_thread)
        ctx = contextvars.copy_context()
        return await loop.run_in_executor(
            _http_executor, ctx.run, self._request_content_sync, metric_id, ignore_html, check_antibot
        )

    def _check_antibot(self, metric_id):
        """Check the current response for anti-bot protection, record the result in the route log.
        Returns True if detected. A response is only checked (and logged) once."""
        if self.route_log.get("antibot") is True:
            return True
        try:
            antibot_result = is_antibot(
                headers=self.response.headers_dict,
                body=self.response.text,
                status_code=self.response.status,
            )
            self.route_log["antibot"] = bool(antibot_result.detected)
            if antibot_result.detected:
                provider = getattr(antibot_result, "provider", None)
                detection = getattr(antibot_result, "detection", None)
                self.route_log["antibot_provider"] = str(provider) if provider is not None else None
                self.route_log["antibot_detection"] = str(detection) if detection is not None else None
                self.logger.error(
                    metric_id
                    + " : ANTIBOT PROTECTION detected. You need to expose SOME metadata to allow FAIR assessment -: "
                    + str(antibot_result.detection)
                    + ", "
                    + str(antibot_result.provider)
                )
                return True
        except Exception as e:
            self.logger.debug(f"{metric_id} : antibot detection failed -: {e!s}")
        return False

    @contextlib.contextmanager
    def _host_slot(self):
        """Wait for a turn at the host of request_url and for the end of a pause after a 429"""
        host = _hostname(self.request_url)
        ctx = _request_context.get()
        slot = ctx.host_slot(host) if ctx is not None and host else None
        self._held_slot = slot if slot is not None and slot.acquire(timeout=HOST_SLOT_MAX_WAIT) else None
        try:
            pause = host_pause(host)
            if pause:
                time.sleep(pause)
            yield
        finally:
            self._release_host_slot()

    def _release_host_slot(self):
        slot, self._held_slot = self._held_slot, None
        if slot is not None:
            slot.release()

    def _retry_after_rate_limit(self, opener, redirect_handler, request_headers, metric_id, retry_after):
        """Retries after HTTP 429: up to RATE_LIMIT_RETRIES, waiting as requested by Retry-After, without the header
        2, 4, 8 ... seconds; limited per wait and in total. Other requests to the host are held back meanwhile."""
        waited = 0.0
        # the resolver (e.g. doi.org) and the host which sent the 429 (e.g. the API of Crossref)
        hosts = {_hostname(self.request_url), _hostname(redirect_handler.redirect_url or self.request_url)}
        for attempt in range(1, RATE_LIMIT_RETRIES + 1):
            wait = retry_after_seconds(retry_after)
            if wait is None:
                wait = RATE_LIMIT_DEFAULT_WAIT * 2 ** (attempt - 1)
            wait = min(wait, RATE_LIMIT_MAX_WAIT)
            if waited + wait > RATE_LIMIT_MAX_TOTAL_WAIT:
                break
            for host in hosts:
                pause_host(host, wait)
            wait += random.uniform(0, 0.5)
            self.logger.warning(
                "%s : Received HTTP 429 (too many requests), retry %d of %d after %.1fs -: %s",
                metric_id,
                attempt,
                RATE_LIMIT_RETRIES,
                wait,
                self.request_url,
            )
            time.sleep(wait)  # runs in the HTTP worker thread, the event loop is not blocked
            waited += wait
            redirect_handler.redirect_list = []
            redirect_handler.redirect_status_list = []
            redirect_handler.status_list = []
            redirect_handler.redirect_url = None
            self.route_log["rate_limit_retry"] = True
            self.route_log["rate_limit_retries"] = attempt
            try:
                with self._host_slot():
                    retry_response = opener.open(
                        urllib.request.Request(self.request_url, headers=request_headers), timeout=10
                    )
                self._set_response_object(retry_response, redirect_handler)
                return
            except urllib.error.HTTPError as e:
                self._set_response_object(e, redirect_handler)
                if e.code != 429:
                    # answered, e.g. 406: the format is not available
                    self.logger.warning(
                        "%s : Request failed after HTTP 429 and retry, status code -: %s, %s",
                        metric_id,
                        e.code,
                        self.request_url,
                    )
                    return
                retry_after = e.headers.get("Retry-After")
            except Exception as e:
                self.logger.warning("%s : Retry after HTTP 429 failed -: %s, %s", metric_id, e, self.request_url)
                return
        self.logger.warning(
            "%s : Host still answers with HTTP 429 (too many requests), giving up -: %s", metric_id, self.request_url
        )

    @staticmethod
    def _header_content_type(headers):
        try:
            ct = headers.get("Content-Type") or ""
        except Exception:
            ct = ""
        return ct.split(";", 1)[0].strip().lower()

    def _restore_from_cache(self, cached):
        self.response.content = cached["response_content"]
        self.response.content_type = self.route_log["content_type"] = cached["content_type"]
        self.response.content_size = cached["content_size"]
        self.response.truncated = cached["content_truncated"]
        self._set_content_type_info(
            cached.get("declared_content_type", self.response.declared_content_type),
            cached.get("detected_content_types") or [],
            cached.get("content_type_conflict", False),
        )

    def _read_body(self, response):
        """Read at most max_content_size + 1 bytes, but stop at the body read deadline."""
        limit = self.max_content_size + 1
        deadline = time.monotonic() + HTTP_BODY_READ_DEADLINE
        # read1: at most one socket read per call, so the deadline is checked regularly
        reader = getattr(response, "read1", None) or response.read
        chunks = []
        size = 0
        try:
            while size < limit:
                if time.monotonic() > deadline:
                    self._read_timed_out = True
                    self.route_log["read_timeout"] = True
                    self.logger.warning(
                        "%s : Reading response body exceeded %ss, using %d bytes received so far -: %s",
                        self.metric_id,
                        HTTP_BODY_READ_DEADLINE,
                        size,
                        self.request_url,
                    )
                    try:
                        response.close()
                    except Exception:
                        pass
                    break
                chunk = reader(min(_HTTP_READ_CHUNK, limit - size))
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
        except IncompleteRead as e:
            if e.partial:
                chunks.append(e.partial)
            self.logger.warning(
                "%s : Incomplete HTTP response, using partial content: received %d bytes",
                self.metric_id,
                size + len(e.partial or b""),
            )
        except TimeoutError:
            self._read_timed_out = True
            self.route_log["read_timeout"] = True
            self.logger.warning(
                "%s : Socket timeout while reading body, using %d bytes received so far -: %s",
                self.metric_id,
                size,
                self.request_url,
            )
        content = b"".join(chunks)
        # decompress before anything looks at the content (formerly done after type detection and parsing)
        try:
            content_encoding = (response.headers.get("Content-Encoding") or "").strip().lower()
        except Exception:
            content_encoding = ""
        if content and content_encoding == "gzip":
            try:
                content = gzip.decompress(content)
                self.logger.info("%s : Retrieved gzipped content" % self.metric_id)
            except Exception as e:
                self.logger.warning("%s : Could not decompress gzipped content -: %s" % (self.metric_id, e))
        return content

    def _set_response_object(self, response, redirect_handler=None):
        # headers, status and redirects are always taken from the live response,
        # the metrics need them to judge content negotiation
        self.response.headers = response.headers
        self.response.url = response.url  # final URL, used for mime type guessing
        self.response.redirect_url = self.route_log["redirect_url"] = response.url
        self.response.content_type = self.route_log["content_type"] = self.response.headers.get("Content-Type")
        self._set_content_type_info(self._header_content_type(response.headers) or None, [], False)
        self.response.content_size = 0
        self.response.truncated = False
        self.response.content = None

        self.response.status = getattr(response, "status", getattr(response, "code", None))
        self.response.error = None
        if redirect_handler is not None:
            if redirect_handler.redirect_list:
                self.response.redirect_url = redirect_handler.redirect_url
                self.response.redirect_list = redirect_handler.redirect_list
                self.response.redirect_status_list = redirect_handler.redirect_status_list
                self.response.status_list = redirect_handler.status_list

        # cache lookup BEFORE reading the body: typical case is a server that answers
        # every Accept header with the same text/html landing page
        self._from_cache = False
        self._read_timed_out = False
        self._cache_key = None
        header_ct = self._header_content_type(response.headers)
        if self.checked_content is not None and header_ct and self.response.status == 200:
            self._cache_key = (str(response.url), header_ct)
            cached = self.checked_content.get(self._cache_key)
            if cached is not None:
                try:
                    response.close()
                except Exception:
                    pass
                self._restore_from_cache(cached)
                self._from_cache = True
                self.route_log["from_cache"] = True
                self.logger.info(
                    "{} : Using cached response content (body not downloaded) {} - {}".format(
                        self.metric_id, cached["content_type"], response.url
                    )
                )
                return

        self.response.content = self._read_body(response)

        if self.response.content:
            # the content is kept as received (formerly non UTF-8 content was re-encoded here, which
            # destroyed binary content and other charsets); response.text decodes it
            self.response.content_size = len(self.response.content)
            if self.response.content_size > self.max_content_size:
                self.response.truncated = True

            if self.response.truncated is True and self.response.content_size > 0:
                try:
                    self.response.content = self.response.content.rsplit(b"\n", 1)[0]
                except Exception as e:
                    self.logger.debug("%s : Could not cut truncated content at line end -: %s", self.metric_id, e)

            self._detect_content_types()
            self.response.content_type = self.route_log["content_type"] = self._detect_mime_type()

            if self.response.truncated:
                self.logger.warning(
                    "{} : Downloaded content has been TRUNCATED by F-UJI since it is larger than: -: {}".format(
                        self.metric_id, str(self.max_content_size)
                    )
                )
            # cache the downloaded content (the lookup happens above, before the body is read);
            # incomplete content (read timeout) is not cached
            if (
                self.checked_content is not None
                and self._cache_key is not None
                and self.response.status == 200
                and not self._read_timed_out
            ):
                self.checked_content[self._cache_key] = {
                    "response_content": self.response.content,
                    "content_type": self.response.content_type,
                    "content_size": self.response.content_size,
                    "content_truncated": self.response.truncated,
                    "declared_content_type": self.response.declared_content_type,
                    "detected_content_types": list(self.response.detected_content_types),
                    "content_type_conflict": self.response.content_type_conflict,
                }

        # remember the document so that later requests can find out where their URL came from
        try:
            link_header = response.headers.get("Link")
        except Exception:
            link_header = None
        # error pages (404 etc.) often link to arbitrary pages -> only successful responses and tombstones
        if self.response.status is not None and (200 <= self.response.status < 300 or self.response.status == 410):
            self._register_document(response.url, link_header, self.response.content)

    def _open_with_tls_fallback(self, opener, https_handler, redirect_handler, request, metric_id):
        """Open with certificate verification; on a TLS error retry once without verification.
        The result is recorded in route_log['tls_verified'] (None: no https involved)."""
        try:
            response = opener.open(request, timeout=10)
        except urllib.error.HTTPError:
            self._record_tls_verified(redirect_handler)
            raise
        except Exception as e:
            if not _is_tls_error(e):
                raise
            reason = getattr(e, "reason", e)
            self.route_log["tls_verified"] = False
            self.route_log["tls_error"] = str(reason)
            self.logger.warning(
                "%s : TLS certificate verification failed, retrying without verification -: %s, %s",
                metric_id,
                reason,
                self.request_url,
            )
            https_handler.verify = False
            redirect_handler.redirect_list = []
            redirect_handler.redirect_status_list = []
            redirect_handler.status_list = []
            redirect_handler.redirect_url = None
            return opener.open(request, timeout=10)
        self._record_tls_verified(redirect_handler)
        return response

    def _record_tls_verified(self, redirect_handler):
        urls = [self.request_url, *redirect_handler.redirect_list]
        if any(str(u).lower().startswith("https://") for u in urls):
            self.route_log["tls_verified"] = True

    def _retry_with_browser_user_agent(self, opener, redirect_handler, request_headers, metric_id):
        retry_headers = dict(request_headers)
        retry_headers["User-Agent"] = self.browser_like_user_agent
        # redirects of the failed attempt should not be mixed into the retry
        redirect_handler.redirect_list = []
        redirect_handler.redirect_status_list = []
        redirect_handler.status_list = []
        redirect_handler.redirect_url = None
        self.route_log["user_agent_retry"] = True
        try:
            retry_response = opener.open(urllib.request.Request(self.request_url, headers=retry_headers), timeout=10)
            self._set_response_object(retry_response, redirect_handler)
            self.route_log["user_agent_retry_success"] = True
            self.logger.warning(
                "%s : Retry with browser-like User-Agent succeeded, the host blocks the F-UJI User-Agent -: %s",
                metric_id,
                self.request_url,
            )
        except urllib.error.HTTPError as e:
            self._set_response_object(e, redirect_handler)
            self.route_log["user_agent_retry_success"] = False
            self.logger.error(
                "%s : Retry with browser-like User-Agent failed too, status code -: %s, %s",
                metric_id,
                e.code,
                self.request_url,
            )
        except Exception as e:
            self.route_log["user_agent_retry_success"] = False
            self.logger.error(
                "%s : Retry with browser-like User-Agent failed -: %s, %s", metric_id, e, self.request_url
            )

    # ---------- request memo
    # Within one assessment the same URL is often requested several times with the same Accept header:
    # content negotiation on the PID redirects to the landing page, which is a target of its own, the PID
    # check is repeated, typed links point to the landing page ... The memo key (URL, Accept, Authorization,
    # max size) is known BEFORE sending - unlike the content cache (final URL, Content-Type), which only
    # saves downloading the body. Identical requests wait for the running one and take over its response;
    # a request whose redirect reaches a target already requested with the same Accept header stops there
    # and takes over that response (keeping its own redirects, e.g. PID resolver -> landing page).

    def _memo_auth(self, url):
        """Authorization header value which is sent to url (None: none)"""
        auth_header = self._auth_header()
        if not auth_header:
            return None
        auth_hosts = self._auth_hosts()
        if auth_hosts is None or _hostname(url) in auth_hosts:
            return auth_header
        return None

    def _memo_acquire(self, memo_ctx, key):
        """-> (entry, is_owner)"""
        with memo_ctx.memo_lock:
            entry = memo_ctx.request_memo.get(key)
            if entry is None:
                entry = _MemoEntry(key[0], key[1])
                memo_ctx.request_memo[key] = entry
                return entry, True
            return entry, False

    @staticmethod
    def _memo_primary(entry):
        while entry is not None and entry.primary is not None:
            entry = entry.primary
        return entry

    def _memo_wait(self, memo_ctx, entry, own_entry=None):
        """Wait for entry, return its snapshot or None. A wait which would close a cycle
        (the other request waits - directly or indirectly - for this one) is not started."""
        if entry.event.is_set():
            return entry.snapshot
        own_primary = self._memo_primary(own_entry)
        with memo_ctx.memo_lock:
            other = self._memo_primary(entry)
            seen = set()
            while other is not None and id(other) not in seen:
                if other is own_primary:
                    return None
                seen.add(id(other))
                other = self._memo_primary(other.waiting_for)
            if own_primary is not None:
                own_primary.waiting_for = entry
        try:
            entry.event.wait(REQUEST_MEMO_WAIT)
        finally:
            if own_primary is not None:
                own_primary.waiting_for = None
        return entry.snapshot if entry.event.is_set() else None

    def _memo_on_redirect(self, new_req, fp, newurl):
        memo_ctx = _request_context.get()
        if memo_ctx is None:
            return
        own = self._memo_entry
        key = _memo_key(newurl, self.accept_type, new_req.get_header("Authorization"), self.max_content_size)
        with memo_ctx.memo_lock:
            entry = memo_ctx.request_memo.get(key)
            if entry is None:
                if own is not None:
                    # this request now stands for the redirect target too
                    alias = _MemoEntry(
                        key[0],
                        key[1],
                        primary=own,
                        chain_offset=len(self._redirect_handler.redirect_list),
                    )
                    own.aliases.append(alias)
                    memo_ctx.request_memo[key] = alias
                return
            if self._memo_primary(entry) is own and own is not None:
                return  # redirect loop back to a URL of this request
        # the other request may need the turn at the host
        self._release_host_slot()
        snapshot = self._memo_wait(memo_ctx, entry, own)
        if snapshot is not None:
            try:
                fp.read()
                fp.close()
            except Exception as e:
                self.logger.debug("%s : closing redirect response failed -: %s", self.metric_id, e)
            raise _MemoHit(snapshot)

    def _memo_snapshot(self):
        r = self.response
        if r.status is None or not (100 <= r.status < 500) or r.status in (408, 429) or self._read_timed_out:
            return None  # errors may be transient: no reuse
        return {
            "request_url": self.request_url,
            "accept": self.accept_type,
            "url": r.url,
            "status": r.status,
            "headers": r.headers,
            "content": r.content,
            "content_type": r.content_type,
            "declared_content_type": r.declared_content_type,
            "detected_content_types": list(r.detected_content_types or []),
            "content_type_conflict": r.content_type_conflict,
            "content_size": r.content_size,
            "truncated": r.truncated,
            "redirect_url": r.redirect_url,
            "redirect_list": list(r.redirect_list or []),
            "redirect_status_list": list(r.redirect_status_list or []),
            "status_list": list(r.status_list or []),
            "tls_verified": self.route_log.get("tls_verified"),
        }

    def _apply_snapshot(self, snapshot, own_redirects=None):
        """Take over a memo response. own_redirects: (redirect_list, redirect_status_list, status_list)
        of this request up to the point where it met the memo entry."""
        r = self.response
        r.url = snapshot["url"]
        r.status = snapshot["status"]
        r.headers = snapshot["headers"]
        r.content = snapshot["content"]
        r.content_type = snapshot["content_type"]
        self._set_content_type_info(
            snapshot.get("declared_content_type"),
            snapshot.get("detected_content_types") or [],
            snapshot.get("content_type_conflict", False),
        )
        r.content_size = snapshot["content_size"]
        r.truncated = snapshot["truncated"]
        own_list, own_status_list, own_codes = own_redirects or ([], [], [])
        r.redirect_list = list(own_list) + list(snapshot["redirect_list"])
        r.redirect_status_list = list(own_status_list) + list(snapshot["redirect_status_list"])
        r.status_list = list(own_codes) + list(snapshot["status_list"])
        r.redirect_url = r.redirect_list[-1] if r.redirect_list else snapshot["redirect_url"]
        self.route_log["content_type"] = r.content_type
        self.route_log["redirect_url"] = r.redirect_url
        self.route_log["tls_verified"] = snapshot.get("tls_verified")
        self.route_log["deduplicated"] = {"request_url": snapshot.get("request_url"), "accept": snapshot.get("accept")}
        self.logger.info(
            "%s : Using response of an identical request (not sent again) -: %s as %s, from %s",
            self.metric_id,
            self.request_url,
            self.accept_type,
            snapshot.get("request_url"),
        )

    def _request_content_sync(self, metric_id="", ignore_html=True, check_antibot=False):
        self.metric_id = metric_id
        t_start = time.perf_counter()
        self.route_log["accept"] = self.accept_type
        self._read_timed_out = False
        self._memo_entry = None
        self._held_slot = None
        self._redirect_handler = None
        if self.request_url is None:
            return
        memo_ctx = _request_context.get()
        entry = None
        if memo_ctx is not None:
            key = _memo_key(
                self.request_url, self.accept_type, self._memo_auth(self.request_url), self.max_content_size
            )
            entry, is_owner = self._memo_acquire(memo_ctx, key)
            if not is_owner:
                snapshot = self._memo_wait(memo_ctx, entry)
                entry = None
                if snapshot is not None:
                    self._apply_snapshot(snapshot)
                    self._finish_request(metric_id, check_antibot, t_start)
                    return
                # no reusable response (error or still running): send an own request, without memo entry
            self._memo_entry = entry
        snapshot = None
        try:
            try:
                self._send_request_sync(metric_id)
            except _MemoHit as hit:
                rh = self._redirect_handler
                own = (rh.redirect_list, rh.redirect_status_list, rh.status_list) if rh is not None else None
                self._apply_snapshot(hit.snapshot, own)
            snapshot = self._memo_snapshot()
        finally:
            if entry is not None:
                entry.complete(snapshot)
                # entries without a reusable response are removed: later identical requests send their own
                with memo_ctx.memo_lock:
                    for k in [
                        k
                        for k, v in memo_ctx.request_memo.items()
                        if v.event.is_set() and v.snapshot is None and self._memo_primary(v) is entry
                    ]:
                        del memo_ctx.request_memo[k]
        self._finish_request(metric_id, check_antibot, t_start)

    def _finish_request(self, metric_id, check_antibot, t_start):
        # check if anti-robot software is in place
        # (a 403 response has already been checked; a successful retry is checked again)
        if check_antibot:
            self._check_antibot(metric_id)
        self.route_log["status"] = self.response.status
        self.route_log["duration_s"] = round(time.perf_counter() - t_start, 3)
        if self.route_log_db is not None:
            self.route_log_db.append(self.route_log)

    def _take_redirects(self, redirect_handler):
        """Redirects followed so far, also for a request that failed afterwards (timeout, TLS error ...):
        e.g. FsF-F1-02MD-2 needs the redirect status of a PID even if its target does not answer."""
        if redirect_handler is None:
            return
        self.response.redirect_url = getattr(redirect_handler, "redirect_url", None)
        self.response.redirect_list = getattr(redirect_handler, "redirect_list", [])
        self.response.redirect_status_list = getattr(redirect_handler, "redirect_status_list", [])
        self.response.status_list = getattr(redirect_handler, "status_list", [])
        if self.response.redirect_url:
            self.route_log["redirect_url"] = self.response.redirect_url

    def _send_request_sync(self, metric_id=""):
        tp_response = None
        redirect_handler = None
        if self.request_url is not None:
            try:
                self.logger.info(f"{metric_id} : Retrieving page -: {self.request_url} as {self.accept_type}")
                cookiejar = http.cookiejar.MozillaCookieJar()
                https_handler = FUJIHTTPSHandler()
                auth_header = self._auth_header()
                auth_hosts = self._auth_hosts()
                redirect_handler = FUJIHTTPRedirectHandler(auth_header=auth_header, auth_hosts=auth_hosts)
                redirect_handler.on_redirect = self._memo_on_redirect
                self._redirect_handler = redirect_handler
                opener = urllib.request.build_opener(
                    urllib.request.HTTPCookieProcessor(cookiejar),
                    https_handler,
                    urllib.request.HTTPHandler(),
                    redirect_handler,
                )
                request_headers = {"Accept": self.accept_type, "User-Agent": self.user_agent}
                if auth_header:
                    if auth_hosts is None or _hostname(self.request_url) in auth_hosts:
                        request_headers["Authorization"] = auth_header
                        self.route_log["auth_sent"] = True
                    else:
                        self.logger.debug(
                            f"{metric_id} : Auth token not sent to non allowed host -: {self.request_url}"
                        )
                tp_request = urllib.request.Request(self.request_url, headers=request_headers)
                try:
                    with self._host_slot():
                        tp_response = self._open_with_tls_fallback(
                            opener, https_handler, redirect_handler, tp_request, metric_id
                        )
                    self._set_response_object(tp_response, redirect_handler)
                except urllib.error.HTTPError as e:
                    self._set_response_object(e, redirect_handler)
                    if e.code == 308:
                        self.logger.error(
                            "%s : F-UJI 308 redirect failed, most likely this patch: https://github.com/python/cpython/pull/19588/commits is not installed"
                            % metric_id
                        )
                    elif e.code == 405:
                        # a different User-Agent does not change the allowed methods -> no retry
                        self.logger.warning(
                            "%s : Received a 405 HTTP error (method not allowed) -: %s" % (metric_id, self.request_url)
                        )
                    elif e.code == 403:
                        # anti-bot protection (e.g. JS challenges) is reported, not circumvented;
                        # only a plain User-Agent block is retried with a browser-like User-Agent
                        if self._check_antibot(metric_id):
                            self.logger.warning(
                                "%s : Received a 403 HTTP error caused by anti-bot protection, no retry -: %s"
                                % (metric_id, self.request_url)
                            )
                        elif ALLOW_USER_AGENT_RETRY:
                            self.logger.warning(
                                "%s : Received a 403 HTTP error, the host may deny the User-Agent used (web scraping detection), retrying with browser-like User-Agent..."
                                % metric_id
                            )
                            self._retry_with_browser_user_agent(opener, redirect_handler, request_headers, metric_id)
                        else:
                            self.logger.warning(
                                "%s : Received a 403 HTTP error, the host may deny the User-Agent used (web scraping detection), retry with browser-like User-Agent is disabled -: %s"
                                % (metric_id, self.request_url)
                            )
                    elif e.code == 429:
                        self._retry_after_rate_limit(
                            opener, redirect_handler, request_headers, metric_id, e.headers.get("Retry-After")
                        )
                    elif e.code >= 500:
                        if "doi.org" in self.request_url:
                            self.logger.error(
                                "{} : DataCite/DOI content negotiation failed, status code -: {}, {} - {}".format(
                                    metric_id, self.request_url, self.accept_type, str(e.code)
                                )
                            )
                        else:
                            self.logger.error(
                                "{} : Request failed (status code >=500), status code -: {}, {} - {}".format(
                                    metric_id, self.request_url, self.accept_type, str(e.code)
                                )
                            )
                    elif e.code == 400:
                        self.logger.warning(
                            "{} : Request failed, server did not understand it, status code -: {}, {} - {}".format(
                                metric_id, self.request_url, self.accept_type, str(e.code)
                            )
                        )
                        if "html" in self.accept_type:
                            try:
                                # browsers automatically redirect to https in case a 400 occured for a http URL
                                if redirect_handler.redirect_list:
                                    last_redirect_url = redirect_handler.redirect_list[-1]
                                    if "http://" in last_redirect_url:
                                        self.logger.warning(
                                            "{} : HTTP 400 Error after redirect to http page , trying to redirect to https page for -: {}".format(
                                                metric_id, redirect_handler.redirect_list[-1]
                                            )
                                        )
                                        # This is what Browsers sometimes do:
                                        last_redirect_url = last_redirect_url.replace("http:", "https:")
                                        tp_request = urllib.request.Request(last_redirect_url, headers=request_headers)
                                        tp_response = opener.open(tp_request, timeout=10)
                                        self._set_response_object(tp_response, redirect_handler)
                            except Exception as e:
                                self.logger.warning("%s : http->https redirect fix failed -: %s", metric_id, e)
                    elif e.code == 410:
                        self.logger.warning(
                            "{} : Content GONE, this could be a tombstone page, status code -: {}, {} - {}".format(
                                metric_id, self.request_url, self.accept_type, str(e.code)
                            )
                        )
                        # the error response is already taken as response (_set_response_object(e) above);
                        # setting it again read the consumed body (empty) and dropped the redirects
                    else:
                        self.logger.warning(
                            "{} : Request failed, status code -: {}, {} - {}".format(
                                metric_id, self.request_url, self.accept_type, str(e.code)
                            )
                        )
                except TimeoutError as e:
                    self.logger.warning(
                        "%s : Request timed out after 10 seconds, URL: %s, Accept: %s, Error: %s",
                        metric_id,
                        self.request_url,
                        self.accept_type,
                        str(e),
                    )
                    self.response.status = STATUS_TIMEOUT
                    self.response.error = str(e) or "timed out"
                    self._take_redirects(redirect_handler)
                except urllib.error.URLError as e:
                    self.logger.warning(
                        "{} : Request failed, reason -: {}, {} - URLError: {}".format(
                            metric_id, self.request_url, self.accept_type, str(e)
                        )
                    )
                    # never None: the errno of a timeout or TLS error is None
                    self.response.status = network_error_status(e)
                    self.response.error = str(e.reason)
                    self._take_redirects(redirect_handler)
                except Exception as e:
                    self.logger.debug("%s : Request error traceback", metric_id, exc_info=True)
                    self.logger.warning(
                        "{} : Request failed, reason -: {}, {} - Error: {}".format(
                            metric_id, self.request_url, self.accept_type, str(e)
                        )
                    )
                    # some internal status messages for optional analysis
                    self._take_redirects(redirect_handler)
                    self.response.error = str(e) or type(e).__name__
                    if "NewConnectionError" in str(e):
                        self.response.status = STATUS_CONNECTION_FAILED
                    elif "RemoteDisconnected" in str(e) or isinstance(e, http.client.RemoteDisconnected):
                        self.response.status = STATUS_REMOTE_DISCONNECTED
                    elif "Read timed out" in str(e) or isinstance(e, TimeoutError):
                        self.response.status = STATUS_TIMEOUT
                    elif "ConnectionResetError" in str(e) or isinstance(e, ConnectionResetError):
                        self.response.status = STATUS_CONNECTION_RESET
                    else:
                        self.response.status = STATUS_REQUEST_ERROR
                # redirect logger messages to metadata collection metric
                if metric_id == "FsF-F1-02D":
                    metric_id = "FsF-F2-01M"
            except urllib.error.HTTPError as e:
                self.logger.warning(
                    f"{metric_id} : Content negotiation failed -: accept={self.accept_type}, status={e.code!s} "
                )
                self.response.status = int(e.code)
                if not self.response.redirect_list:
                    self._take_redirects(redirect_handler)
            except urllib.error.URLError as e:
                self.logger.warning(f"{metric_id} : RequestException -: {e.reason} : {self.request_url}")
                if self.response.status is None:
                    self.response.status = network_error_status(e)
                    self.response.error = str(e.reason)
                if not self.response.redirect_list:
                    self._take_redirects(redirect_handler)
            except Exception as e:
                self.logger.warning(f"{metric_id} : Request Failed -: {e!s} : {self.request_url}")
                if self.response.status is None:
                    self.response.status = STATUS_REQUEST_ERROR
                    self.response.error = str(e) or type(e).__name__
                if not self.response.redirect_list:
                    self._take_redirects(redirect_handler)

    async def render_page(self, metric_id=""):
        self.logger.warning(f"{metric_id} : Trying to render JS generated page using a headless browser")
        # before the first await, while the caller is still on the stack
        route_log = self._new_route_log(_find_initiator(), metric_id)
        route_log["method"] = "render"
        self._set_origin(route_log)
        t_start = time.perf_counter()

        html = None
        page = None
        context = None
        try:
            if BrowserManager._browser is None:
                raise RuntimeError("no headless browser available")
            context = await BrowserManager._browser.new_context()
            page = await context.new_page()
            goto_ok = False
            try:
                # 'domcontentloaded' instead of the default 'load': do not wait for images, fonts etc.
                await page.goto(self.request_url, wait_until="domcontentloaded", timeout=RENDER_GOTO_TIMEOUT * 1000)
                goto_ok = True
            except Exception as e:
                if type(e).__name__ != "TimeoutError":
                    raise
                route_log["render_timeout"] = True
                self.logger.warning(
                    f"{metric_id} : JS page rendering did not finish within {RENDER_GOTO_TIMEOUT}s, "
                    f"using the DOM rendered so far -: {self.request_url}"
                )
            if goto_ok:
                try:
                    # give JS a short moment to load metadata via XHR
                    await page.wait_for_load_state("networkidle", timeout=RENDER_NETWORKIDLE_TIMEOUT * 1000)
                except Exception as e:
                    # many SPAs never become idle (polling / websockets)
                    self.logger.debug(f"{metric_id} : networkidle timeout ({e})")
            html = await asyncio.wait_for(page.content(), timeout=RENDER_CLOSE_TIMEOUT)
        except Exception as e:
            self.logger.warning(f"{metric_id} : Rendering JS generated page failed -: {e!s} : {self.request_url}")
        finally:
            for obj in (page, context):
                if obj is not None:
                    try:
                        await asyncio.wait_for(obj.close(), timeout=RENDER_CLOSE_TIMEOUT)
                    except Exception as e:
                        self.logger.debug(f"{metric_id} : closing headless browser page/context failed ({e})")

        route_log["duration_s"] = round(time.perf_counter() - t_start, 3)
        route_log["status"] = 200 if html else None
        if html:
            self._register_document(self.request_url, None, html.encode("utf-8", errors="replace"))
        if self.route_log_db is not None:
            self.route_log_db.append(route_log)
        if html:
            self.logger.info(f"{metric_id} : Javascript page rendering finished")
        return html

    def _set_content_type_info(self, declared, detected, conflict):
        self.response.declared_content_type = self.route_log["declared_content_type"] = declared
        self.response.detected_content_types = list(detected or [])
        self.route_log["detected_content_types"] = list(self.response.detected_content_types)
        self.response.content_type_conflict = self.route_log["content_type_conflict"] = bool(conflict)

    def _detect_content_types(self):
        """Fill detected_content_types (s-uji, from the content only) and content_type_conflict.
        content_type is not changed here."""
        declared = self.response.declared_content_type
        detected = []
        try:
            detected = identify_content_types(self.response.content)
        except Exception as e:
            self.logger.debug("%s : Content type detection failed -: %s", self.metric_id, e)
        conflict = bool(detected) and is_content_type_conflict(declared, detected[0])
        self._set_content_type_info(declared, detected, conflict)
        if conflict:
            # recorded only (route log, debug): the evaluation of a conflict is up to the metrics
            self.logger.debug(
                "%s : Declared content type -: %s, but content looks like -: %s (%s)",
                self.metric_id,
                declared,
                detected[0],
                self.response.url or self.request_url,
            )

    def _detect_mime_type(self):
        mime_type = self.response.content_type
        if mime_type is None and self.response.url:
            mime_type = mimetypes.guess_type(self.response.url, strict=True)[0]
        if mime_type is None:
            # quick check for the most obvious case before the file type identification
            try:
                if re.search(b"<!doctype html>|<html", self.response.content.strip(), re.IGNORECASE) is not None:
                    mime_type = "text/html"
            except Exception as e:
                self.logger.debug("%s : HTML sniffing failed -: %s", self.metric_id, e)
        # file type identification (s-uji)
        if mime_type is None:
            self.logger.info(
                "%s : No content type (mime) given by server, trying to identify mime with s-uji" % self.metric_id
            )
            try:
                # the file name (extension) is used as additional evidence by s-uji
                filename = urllib.parse.urlsplit(str(self.response.url or self.request_url)).path.rsplit("/", 1)[-1]
                mime_type = identify_mime(self.response.content, filename or None)
            except Exception as e:
                self.logger.info(f"{self.metric_id} : s-uji content type identification failed -: E: {e}")
            if mime_type:
                self.route_log["mime_identified"] = mime_type
        if not mime_type:
            mime_type = "application/octet-stream"

        if "application/xhtml+xml" in mime_type:
            try:
                if re.search(b"<!doctype html>|<html", self.response.content.strip(), re.IGNORECASE) is None:
                    mime_type = "text/xml"
            except Exception as e:
                self.logger.debug("%s : HTML sniffing failed -: %s", self.metric_id, e)

        if "text/plain" in mime_type:
            self.logger.info(
                "%s : Plain text has been responded as content type, could be a RDF document! Trying to verify"
                % self.metric_id
            )
            # try to find type by url using rdflib
            if self.response.url:
                guessed_format = rdflib.util.guess_format(self.response.url)

                if guessed_format in self.rdf_type_dict:
                    mime_type = self.rdf_type_dict[guessed_format]

        mime_type = mime_type.split(";", 1)[0]

        return mime_type

    async def content_negotiate(
        self,
        metric_id="",
        ignore_html=True,
        check_antibot=False,
        initiator=None,
    ):
        """Retrieve request_url with the set Accept type and return the response (ResponseData).

        The content is returned as retrieved (gzip decompressed), parsing is up to the caller.
        ignore_html: no longer used, kept for compatibility
        initiator: caller to record in the route log, default: detected from the call stack"""
        initiator = initiator or find_initiator()  # before the first await
        await self.request_content(
            _initiator=initiator,
            metric_id=metric_id,
            check_antibot=check_antibot,
        )
        if self.response.status == 200 and not self.response.content:
            self.logger.warning(f"{metric_id} : Empty response received from -: {self.request_url}, {self.accept_type}")
        return self.response
