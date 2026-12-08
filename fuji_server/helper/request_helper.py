# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import gzip
import http.client
import http.cookiejar
import json
import mimetypes
import os
import re
import ssl
import sys
import time
import urllib
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from enum import Enum
from http.client import IncompleteRead

import rdflib
from is_antibot import is_antibot
from lxml import etree

from fuji_server.helper.browser_manager import BrowserManager
from fuji_server.helper.metadata_collector import MetadataFormats
from fuji_server.helper.mime_helper import identify_mime
from fuji_server.helper.preprocessor import Preprocessor

# Dedicated thread pool for blocking HTTP requests (urllib).
# Keeps slow servers from occupying asyncio's default executor, which is shared with
# asyncio.to_thread() calls elsewhere (parsing, ...).
HTTP_MAX_WORKERS = int(os.environ.get("FUJI_HTTP_MAX_WORKERS", "32"))
# Upper bound in seconds for reading one response body. urllib's timeout=10 applies per
# socket operation only, so a server trickling data could otherwise keep a thread busy for minutes.
HTTP_BODY_READ_DEADLINE = float(os.environ.get("FUJI_HTTP_BODY_READ_DEADLINE", "30"))
_HTTP_READ_CHUNK = 64 * 1024
# HTTP 429: one retry after Retry-After seconds, capped (the default if the header is missing or a date)
RATE_LIMIT_MAX_WAIT = float(os.environ.get("FUJI_RATE_LIMIT_MAX_WAIT", "5"))
RATE_LIMIT_DEFAULT_WAIT = 2.0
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

    def redirect_request(self, req, fp, code, msg, hdrs, newurl):
        self.redirect_url = newurl
        self.redirect_list.append(newurl)
        self.redirect_status_list.append((newurl, code))
        self.status_list.append(code)
        new_req = super().redirect_request(req, fp, code, msg, hdrs, newurl)
        if new_req is None or not self.auth_header:
            return new_req
        # urllib copies all headers to the redirected request, including Authorization.
        # Credentials only go to allowed hosts and never over a downgraded (https -> http) connection;
        # a redirect from e.g. doi.org to an allowed repository host gets them added.
        if self._auth_allowed(req, newurl):
            new_req.add_header("Authorization", self.auth_header)
        else:
            new_req.remove_header("Authorization")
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


class ResponseData:
    def __init__(self):
        self.status = 0
        self.headers = {}
        self.content = None
        self.url = None
        self.truncated = False
        self.content_type = None
        self.content_size = 0
        self.content_length = 0
        self.charset = None
        self.content_encoding = None
        self.redirect_url = None
        self.redirect_list = []
        self.redirect_status_list = []
        self.status_list = []
        self.parsed_content = None
        self.parse_format = None

    def getHeader(self):
        return dict(self.headers or {})

    def getContent(self):
        return self.content

    def getParsedResponse(self):
        return self.parsed_content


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
        self.checked_content_hash = None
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
        # print('REQUEST HELPER CACHE: ', len(self.checked_content))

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
            "duration_s": None,
            "read_timeout": False,
            "user_agent_retry": False,
            "user_agent_retry_success": None,
            "rate_limit_retry": False,
            "auth_sent": False,
            "render_timeout": False,
            "tls_verified": None,
            "tls_error": None,
            "parse_error": None,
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

    def getAcceptType(self):
        return self.accept_type

    def setRequestUrl(self, url):
        self.request_url = url

    """def content_decode(self, content):
        if isinstance(content, "str"):
            pass
        return True"""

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
            body = self.response.content
            if isinstance(body, bytes):
                body = body.decode("utf-8", errors="replace")
            antibot_result = is_antibot(
                headers=self.response.getHeader(),
                body=body,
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

    def _retry_after_rate_limit(self, opener, redirect_handler, request_headers, metric_id, retry_after):
        """One retry after HTTP 429, waiting as requested by Retry-After (capped)."""
        wait = RATE_LIMIT_DEFAULT_WAIT
        try:
            if retry_after is not None:
                wait = float(retry_after)  # only the seconds form, an HTTP date falls back to the default
        except ValueError:
            pass
        wait = max(0.0, min(wait, RATE_LIMIT_MAX_WAIT))
        self.logger.warning(
            "%s : Received HTTP 429 (too many requests), retrying once after %.1fs -: %s",
            metric_id,
            wait,
            self.request_url,
        )
        time.sleep(wait)  # runs in the HTTP worker thread, the event loop is not blocked
        redirect_handler.redirect_list = []
        redirect_handler.redirect_status_list = []
        redirect_handler.status_list = []
        redirect_handler.redirect_url = None
        self.route_log["rate_limit_retry"] = True
        try:
            retry_response = opener.open(urllib.request.Request(self.request_url, headers=request_headers), timeout=10)
            self._set_response_object(retry_response, redirect_handler)
        except urllib.error.HTTPError as e:
            self._set_response_object(e, redirect_handler)
            self.logger.warning(
                "%s : Retry after HTTP 429 failed, status code -: %s, %s", metric_id, e.code, self.request_url
            )
        except Exception as e:
            self.logger.warning("%s : Retry after HTTP 429 failed -: %s, %s", metric_id, e, self.request_url)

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
        self.response.parsed_content = cached["parse_response"]
        self.response.parse_format = cached["format"]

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
        return b"".join(chunks)

    def _set_response_object(self, response, redirect_handler=None):
        # headers, status and redirects are always taken from the live response,
        # the metrics need them to judge content negotiation
        self.response.headers = response.headers
        self.response.url = response.url  # final URL, used for mime type guessing
        self.response.redirect_url = self.route_log["redirect_url"] = response.url
        self.response.content_type = self.route_log["content_type"] = self.response.headers.get("Content-Type")
        self.response.content_length = response.headers.get("Content-Length")
        self.response.content_size = 0
        self.response.truncated = False
        self.response.content = None
        self.response.parsed_content = None
        self.response.parse_format = None

        self.response.status = getattr(response, "status", getattr(response, "code", None))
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
                self.checked_content_hash = self._cache_key
                self.route_log["from_cache"] = True
                self.logger.info(
                    "{} : Using cached response content (body not downloaded) {} - {}".format(
                        self.metric_id, cached["content_type"], response.url
                    )
                )
                return

        self.response.content = self._read_body(response)

        if self.response.content:
            try:
                self.response.content.decode("utf-8")
            except (UnicodeDecodeError, AttributeError):
                self.logger.warning("%s : Content UTF-8 encoding problem, trying to fix.. " % self.metric_id)
                self.response.content = self.response.content.decode("utf-8", errors="replace").encode("utf-8")
            self.response.content_size = len(self.response.content)
            if self.response.content_size > self.max_content_size:
                self.response.truncated = True

            if self.response.truncated is True and self.response.content_size > 0:
                try:
                    self.response.content = self.response.content.rsplit(b"\n", 1)[0]
                except Exception as e:
                    self.logger.debug("%s : Could not cut truncated content at line end -: %s", self.metric_id, e)

            self.response.content_type = self.route_log["content_type"] = self._detect_mime_type()

            self.response.parse_format, self.response.parsed_content = self._set_format_and_parsed_content()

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

    def _request_content_sync(self, metric_id="", ignore_html=True, check_antibot=False):

        # async def request_content(self, metric_id="", ignore_html=True):
        self.metric_id = metric_id
        tp_response = None
        t_start = time.perf_counter()
        self.route_log["accept"] = self.accept_type
        if self.request_url is not None:
            try:
                self.logger.info(f"{metric_id} : Retrieving page -: {self.request_url} as {self.accept_type}")
                cookiejar = http.cookiejar.MozillaCookieJar()
                https_handler = FUJIHTTPSHandler()
                auth_header = self._auth_header()
                auth_hosts = self._auth_hosts()
                redirect_handler = FUJIHTTPRedirectHandler(auth_header=auth_header, auth_hosts=auth_hosts)
                opener = urllib.request.build_opener(
                    urllib.request.HTTPCookieProcessor(cookiejar),
                    https_handler,
                    urllib.request.HTTPHandler(),
                    redirect_handler,
                )
                request_headers = {"Accept": self.accept_type, "User-Agent": self.user_agent}
                # print('HEADERS: ',request_headers)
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
                        try:
                            tp_response = e  # so take the error response as response instead
                            self._set_response_object(tp_response)
                        except Exception as e:
                            self.logger.warning("%s : Could not use 410 response content -: %s", metric_id, e)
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
                    self.response.status = 603
                except urllib.error.URLError as e:
                    self.logger.warning(
                        "{} : Request failed, reason -: {}, {} - URLError: {}".format(
                            metric_id, self.request_url, self.accept_type, str(e)
                        )
                    )
                    self.response.status = 900
                    if hasattr(e.reason, "errno"):
                        self.response.status = e.reason.errno
                    if redirect_handler:
                        self.response.redirect_url = getattr(redirect_handler, "redirect_url", None)
                        self.response.redirect_list = getattr(redirect_handler, "redirect_list", [])
                        self.response.redirect_status_list = getattr(redirect_handler, "redirect_status_list", [])
                        self.response.status_list = getattr(redirect_handler, "status_list", [])
                except Exception as e:
                    self.logger.debug("%s : Request error traceback", metric_id, exc_info=True)
                    self.logger.warning(
                        "{} : Request failed, reason -: {}, {} - Error: {}".format(
                            metric_id, self.request_url, self.accept_type, str(e)
                        )
                    )
                    # some internal status messages for optional analysis
                    try:
                        self.response.redirect_url = redirect_handler.redirect_url
                        self.response.redirect_list = redirect_handler.redirect_list
                        self.response.redirect_status_list = redirect_handler.redirect_status_list
                        self.response.status_list = redirect_handler.status_list
                    except:
                        pass
                    if "NewConnectionError" in str(e):
                        self.response.status = 601
                    elif "RemoteDisconnected" in str(e):
                        self.response.status = 602
                    elif "Read timed out" in str(e):
                        self.response.status = 603
                    elif "ConnectionResetError" in str(e):
                        self.response.status = 604
                    else:
                        self.response.status = 1000
                # redirect logger messages to metadata collection metric
                if metric_id == "FsF-F1-02D":
                    metric_id = "FsF-F2-01M"
            # except requests.exceptions.SSLError as e:
            except urllib.error.HTTPError as e:
                self.logger.warning(
                    f"{metric_id} : Content negotiation failed -: accept={self.accept_type}, status={e.code!s} "
                )
                self.response.status = int(e.code)
            except urllib.error.URLError as e:
                self.logger.warning(f"{metric_id} : RequestException -: {e.reason} : {self.request_url}")
            except Exception as e:
                self.logger.warning(f"{metric_id} : Request Failed -: {e!s} : {self.request_url}")

            # check if anti-robot software is in place
            # (a 403 response has already been checked; a successful retry is checked again)
            if check_antibot:
                self._check_antibot(metric_id)

            self.route_log["status"] = self.response.status
            self.route_log["duration_s"] = round(time.perf_counter() - t_start, 3)
            if self.route_log_db is not None:
                self.route_log_db.append(self.route_log)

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

    def _detect_mime_type(self):
        mime_type = self.response.content_type
        if mime_type is None and self.response.url:
            # print("RESPONS:", self.response.url, type(self.response.url))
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

    def _set_format_and_parsed_content(self):
        parsed_content = self.response.content
        format = MetadataFormats.HTML
        if self.response.content_type is not None:
            if "text/plain" in self.response.content_type:
                format = MetadataFormats.TEXT
            # elif self.response.content_type in ["application/xml", "text/xml"]:
            #        format = MetadataFormats.XML
            elif str(self.response.content_type).endswith("xml"):
                # in case the such a XML indeed is a RDF:
                root_element = ""
                try:
                    xmlparser = etree.XMLParser(strip_cdata=False, recover=True)
                    xmltree = etree.XML(self.response.content, xmlparser)
                    root_element = xmltree.tag
                    parsed_content = etree.tostring(xmltree)
                except Exception:
                    self.logger.warning("%s : Parsing XML document failed !" % self.metric_id)
                if re.match(r"(\{.+\})?RDF", root_element):
                    self.logger.info("%s : Expected XML but found RDF document by root tag!" % self.metric_id)
                    format = MetadataFormats.RDF
                else:
                    self.logger.info(
                        "%s : Found XML document based on responded content type: %s",
                        self.metric_id,
                        self.response.content_type,
                    )
                    format = MetadataFormats.XML
            elif self.response.content_type in self.rdf_type_dict.values():
                format = MetadataFormats.RDF
            elif "html" in self.response.content_type:
                format = MetadataFormats.HTML
            elif "json" in self.response.content_type:  # or "linkset" in self.response.content_type:
                format = MetadataFormats.JSON
                try:
                    parsed_content = json.loads(self.response.content)
                except ValueError as e:  # JSONDecodeError and UnicodeDecodeError
                    parsed_content = None
                    self.route_log["parse_error"] = f"invalid JSON: {e!s}"
                    self.logger.warning(
                        "%s : Content type is %s but the content is not valid JSON -: %s",
                        self.metric_id,
                        self.response.content_type,
                        e,
                    )

            # since we already parse HTML in the landing page we ignore this and do not parse again
            """if ignore_html is False:
                self.logger.info("%s : Found HTML page!" % metric_id)
            else:
                self.logger.info("%s : Ignoring HTML response" % metric_id)"""

        self.response.parsed_content = parsed_content
        self.response.parse_format = format
        return format, parsed_content

    def handle_content(self, metric_id, ignore_html):
        # format = MetadataFormats.HTML
        format = self.response.parse_format or MetadataFormats.HTML
        if self.response.content:
            if self._from_cache:
                # already decompressed, parsed and logged when it was cached
                return format, self.response.parsed_content
            # self.http_response = tp_response
            if self.response.headers.get("Content-Encoding") == "gzip":
                self.logger.info("FsF-F2-01M : Retrieving gzipped content")
                self.response.content = gzip.decompress(self.response.content)
            if self.response.headers.get("Content-Type") == "application/zip":
                self.logger.warning(
                    "FsF-F2-01M : Received zipped content which contains several files, therefore skipping tests"
                )
                self.response.content = None
                format = None
            """print(
                "{} : Content negotiation on {} accept={}, status={}, content-type={} ".format(
                    metric_id, self.request_url, self.accept_type, str(self.response.status), str(self.response.content_type)
                )
            )"""
            if self.response.status in [200]:
                if self.response.truncated:
                    self.logger.warning(
                        "{} : Downloaded content has been TRUNCATED by F-UJI since it is larger than: -: {}".format(
                            metric_id, str(self.max_content_size)
                        )
                    )
                if format:
                    if (
                        self.checked_content is not None
                        and self._cache_key is not None
                        and not getattr(self, "_read_timed_out", False)
                    ):
                        # cache downloaded content, key: (final URL, Content-Type header)
                        self.checked_content_hash = self._cache_key
                        self.checked_content[self._cache_key] = {
                            "format": format,
                            "parse_response": self.response.parsed_content,
                            "response_content": self.response.content,
                            "content_type": self.response.content_type,
                            "content_size": self.response.content_size,
                            "content_truncated": self.response.truncated,
                        }
                else:
                    self.logger.warning(f"{metric_id} : Content-type is NOT SPECIFIED")
            else:
                self.logger.warning(
                    f"{metric_id} : NO successful response received, status code -: {self.response.status!s}"
                )
        else:
            self.logger.warning(f"{metric_id} : No response received from -: {self.request_url}, {self.accept_type}")
        return format, self.response.parsed_content

    """async def content_negotiate(self, metric_id="", ignore_html=True, check_antibot=False):
        response = await self.request_content(metric_id, ignore_html, check_antibot)
        format = self.handle_content(response, metric_id, ignore_html)
        return format, self.parse_response"""

    async def content_negotiate(
        self,
        metric_id="",
        ignore_html=True,
        check_antibot=False,
        initiator=None,
    ):
        """initiator: caller to record in the route log, default: detected from the call stack"""
        initiator = initiator or find_initiator()  # before the first await
        await self.request_content(
            _initiator=initiator,
            metric_id=metric_id,
            check_antibot=check_antibot,
        )

        result = self.handle_content(
            metric_id=metric_id,
            ignore_html=ignore_html,
        )

        return result
