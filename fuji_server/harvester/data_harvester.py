# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import asyncio
import io
import os
import re
import time
import urllib
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait
from ftplib import FTP_TLS

from idutils import is_url

from fuji_server.helper.identifier_helper import IdentifierHelper
from fuji_server.helper.mime_helper import identify_content_types, identify_file, normalize_content_type
from fuji_server.helper.request_helper import (
    FUJIHTTPRedirectHandler,
    FUJIHTTPSHandler,
    RequestHelper,
    decode_content,
    get_request_context,
    network_error_status,
)

# data files are downloaded by a shared pool: limits the load on the servers,
# also when several assessments run at the same time
MAX_PARALLEL_DATA_DOWNLOADS = int(os.environ.get("FUJI_MAX_PARALLEL_DATA_DOWNLOADS", "8"))
# maximum time to read one data file (the socket timeout only applies to a single read)
DATA_READ_DEADLINE = float(os.environ.get("FUJI_DATA_READ_DEADLINE", "20"))
# mime types whose content is text (besides text/*, +xml, +json): text is extracted for the data content tests
TEXT_MIME_TYPES = {
    "application/json",
    "application/ld+json",
    "application/xml",
    "application/javascript",
    "application/x-ndjson",
    "application/csv",
    "application/x-yaml",
    "application/yaml",
    "application/sql",
}


def is_text_mime(mime):
    mime = str(mime or "").split(";")[0].strip().lower()
    return mime.startswith("text/") or mime.endswith(("+xml", "+json")) or mime in TEXT_MIME_TYPES


_download_executor = ThreadPoolExecutor(max_workers=MAX_PARALLEL_DATA_DOWNLOADS, thread_name_prefix="fuji-data")

# Prevent the "unknown url type" validation rejection
if "ftps" not in urllib.parse.uses_netloc:
    urllib.parse.uses_netloc.append("ftps")


class FTPSHandler(urllib.request.BaseHandler):
    def ftps_open(self, req):
        url = req.full_url
        parsed = urllib.parse.urlparse(url)

        host = parsed.hostname
        port = parsed.port or 990
        user = parsed.username or "anonymous"
        passwd = parsed.password or ""
        remote_path = urllib.parse.unquote(parsed.path)

        if remote_path.endswith("/") or not remote_path:
            raise IsADirectoryError("URL points to a directory, not a file.")

        try:
            ftps = FTP_TLS()
            timeout = req.timeout
            if not isinstance(timeout, (int, float)):
                timeout = 10
            ftps.connect(host, port, timeout=timeout)
            ftps.login(user, passwd)
            ftps.prot_p()
            ftps.set_pasv(True)

            # Stream the data
            data_buffer = io.BytesIO()
            ftp_command = f"RETR {remote_path.lstrip('/')}" if remote_path.startswith("/") else f"RETR {remote_path}"
            ftps.retrbinary(ftp_command, data_buffer.write)

            try:
                ftps.quit()
            except Exception:
                ftps.close()

            data_buffer.seek(0)

            mock_headers = {
                "Content-Type": "application/octet-stream",
                "Content-Length": str(data_buffer.getbuffer().nbytes),
            }
            return urllib.request.addinfourl(data_buffer, mock_headers, url)

        except Exception as ftp_err:
            raise urllib.error.URLError(f"FTPS Transfer Failed: {ftp_err}")


class DataHarvester:
    LOG_SUCCESS = 25
    LOG_FAILURE = 35

    def __init__(self, data_links, logger, landing_page=None, auth_token=None, auth_token_type="Basic", metrics=None):
        self.user_agent = "F-UJI/4.0 (+https://github.com/pangaea-data-publisher/fuji)"
        self.logger = logger
        self.data_links = data_links
        self.auth_token = auth_token
        self.auth_token_type = auth_token_type
        self.metrics = metrics
        self.timeout = 10
        self.max_download_size = 1000000
        self.max_number_per_mime = 5
        self.data = {}
        self.landing_page = landing_page
        self.delay_time = 3
        self.route_log_db = []  # one entry per download, like those of the RequestHelper

    def expand_url(self, url):
        # replace local urls with full path from landing_page URI
        self.logger.info("FsF-R1-01MD : Trying to complete local file name with full path info using landing page URI")
        if self.landing_page:
            if is_url(self.landing_page):
                try:
                    path = os.path.dirname(self.landing_page)
                    url = path + "/" + url
                except:
                    pass
        return url

    # in case experimental mime types are detected add mime types without x. or x. prefix
    def extend_mime_type_list(self, mime_list):
        if isinstance(mime_list, str):
            mime_list = [mime_list]
        for mime in mime_list:
            xm = re.split(r"/(?:[xX][-\.])?", mime)
            if len(xm) == 2:
                if str(xm[0] + "/" + xm[1]) not in mime_list:
                    mime_list.append(str(xm[0] + "/" + xm[1]))
        return mime_list

    def parse_content_size(self, size):
        try:
            bytematch = re.search(r"([0-9]+(?:[\.,][0-9]+)*)\s*([kMGTP]?(?:[Bb](?:ytes?)?))?", str(size))
            if bytematch:
                size = bytematch[1]
                mult = str(bytematch[2])
                size = float(size)
                if mult.startswith("k"):
                    size = size * 1000
                elif mult.startswith("M"):
                    size = size * 1000000
                elif mult.startswith("G"):
                    size = size * 1000000000
                elif mult.startswith("T"):
                    size = size * 1000000000000
                elif mult.startswith("P"):
                    size = size * 1000000000000000
        except Exception as e:
            self.logger.debug(f"FsF-F3-01M : Could not parse content size -: {size} ({e})")
        return size

    def retrieve_all_data(self, scan_content=True):
        # TODO: prioritise scientific files which can be opened by parsers for content analysis
        # choose sample of data_links which are accessible the smallest file per mime type (onbe per mime type)
        sorted_files = {}
        urls_to_check = {}
        # sort data links, here we trust the mime type given by the server
        if self.data_links:
            if isinstance(self.data_links, list):
                for fl in self.data_links:
                    # add more trust for more complete info
                    fl["trust"] = 0
                    if fl.get("size"):
                        fl["size"] = self.parse_content_size(fl["size"])
                        try:
                            float(fl["size"])
                            fl["trust"] += 1
                        except Exception:
                            fl["size"] = None
                    else:
                        fl["size"] = None
                    if fl.get("type") is None:
                        if fl["trust"] > 1:
                            fl["trust"] -= 1
                    elif "/" in str(fl.get("type")):
                        fl["trust"] += 1
                    if sorted_files.get(fl.get("type")):
                        sorted_files[fl.get("type")].append(fl)
                        sorted_files[fl.get("type")] = sorted(
                            sorted_files[fl.get("type")], key=lambda d: d["size"] if d.get("size") else float("inf")
                        )
                    else:
                        sorted_files[fl.get("type")] = [fl]

        for fmime, ft in sorted_files.items():
            if len(ft) > self.max_number_per_mime:
                self.logger.warning(
                    f"FsF-F3-01M : Found more than -: {self.max_number_per_mime!s} data links (out of {len(ft)!s}) of type {fmime} will only take {self.max_number_per_mime!s} for content analysis"
                )
            files_to_check = ft[: self.max_number_per_mime]
            # add the fifth one for compatibility reasons < f-uji 3.0.1, when we took the last of list of length FILES_LIMIT
            if len(self.data_links) >= 5:
                files_to_check.append(self.data_links[4])
            for f in files_to_check:
                url_trust = None
                if urls_to_check.get(f.get("url")):
                    url_trust = urls_to_check.get(f.get("url")).get("trust")
                if not url_trust:
                    url_trust = 0
                if f.get("url") and (not urls_to_check.get(f.get("url")) or url_trust < f.get("trust")):
                    urls_to_check[f.get("url")] = f
        if urls_to_check:
            # hosts allowed to receive the auth token, taken here since the pool threads do not
            # run in the request_context of the assessment
            auth_hosts = self._auth_hosts()
            # downloads run in the shared pool; each one is limited by the socket timeout and
            # DATA_READ_DEADLINE (formerly the join timeouts were without effect and a slowly
            # sending server could stop the assessment)
            futures = [
                _download_executor.submit(self.get_url_data_and_info, urldict, self.timeout, auth_hosts)
                for urldict in urls_to_check.values()
            ]
            wait(futures)
            # taken over here, the pool threads do not run in the request_context of the assessment
            ctx = get_request_context()
            if ctx is not None:
                ctx.route_log_db.extend(self.route_log_db)
                self.route_log_db = []
            for future in futures:
                if future.exception() is not None:
                    self.logger.warning(f"FsF-F3-01M : Data file retrieval failed -: {future.exception()!r}")
        return True

    async def retrieve_all_data_async(self, scan_content=True):
        """retrieve_all_data() without blocking the event loop (asyncio.to_thread copies the request context)"""
        return await asyncio.to_thread(self.retrieve_all_data, scan_content)

    def _auth_hosts(self):
        """Hosts which may receive the auth token: those allowed in the current request_context,
        otherwise only the landing page host. Data links may point to any host."""
        ctx = get_request_context()
        if ctx is not None and ctx.auth_hosts is not None:
            return set(ctx.auth_hosts)
        landing_host = (urllib.parse.urlsplit(str(self.landing_page or "")).hostname or "").lower()
        return {landing_host} if landing_host else set()

    def _read_limited(self, response):
        """Read at most max_download_size bytes within DATA_READ_DEADLINE.
        Returns (content, truncated): truncated if there was more data or the deadline was reached."""
        limit = self.max_download_size + 1  # one byte more to recognise truncation
        deadline = time.monotonic() + DATA_READ_DEADLINE
        reader = getattr(response, "read1", None) or response.read
        chunks = []
        size = 0
        timed_out = False
        while size < limit:
            if time.monotonic() > deadline:
                timed_out = True
                break
            chunk = reader(min(65536, limit - size))
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
        content = b"".join(chunks)
        return content[: self.max_download_size], (size > self.max_download_size or timed_out)

    def _log_download(self, url, status, t_start, response=None):
        """Entry of the route log for a download, used for assessment_status"""
        entry = RequestHelper(url, self.logger, origin=self.landing_page)._new_route_log(
            initiator="data_harvester", metric_id="FsF-F3-01M"
        )
        entry.update(
            accept="*/*",
            status=status,
            duration_s=round(time.perf_counter() - t_start, 3),
            redirect_url=response.geturl() if response is not None else None,
        )
        self.route_log_db.append(entry)

    def get_url_data_and_info(self, urldict, timeout=None, auth_hosts=None):
        timeout = timeout or self.timeout
        header = {"Accept": "*/*", "User-Agent": self.user_agent}
        url = urldict.get("url")
        if url:
            if not is_url(url):
                url = self.expand_url(url)
            response = None
            tail_fetcher = None
            t_start = time.perf_counter()
            status = None  # for the route log
            redirect_status_list = []
            # the token only goes to allowed hosts, also after redirects
            auth_header = None
            if self.auth_token:
                auth_header = self.auth_token_type + " " + self.auth_token
                if (urllib.parse.urlsplit(url).hostname or "").lower() in (auth_hosts or set()):
                    header["Authorization"] = auth_header
            redirect_handler = FUJIHTTPRedirectHandler(auth_header=auth_header, auth_hosts=auth_hosts or set())
            try:
                # certificates are not verified (as before): only the content of the data files is analysed
                https_handler = FUJIHTTPSHandler()
                https_handler.verify = False
                # own opener per download; install_opener() set it globally for the whole process before
                opener = urllib.request.build_opener(
                    https_handler,
                    urllib.request.HTTPHandler(),
                    urllib.request.FTPHandler(),
                    FTPSHandler(),
                    redirect_handler,
                )
                request = urllib.request.Request(url, headers=header)
                response = opener.open(request, timeout=timeout)
                status = response.getcode()
                redirect_status_list = redirect_handler.status_list

                def tail_fetcher(nbytes):
                    """The last nbytes of the file (HTTP range request): (bytes, total size) or (None, None)."""
                    return self._fetch_tail(opener, url, header, nbytes, timeout)

            except urllib.error.HTTPError as e:
                self.logger.warning(f"FsF-F3-01M : Content identifier inaccessible -: {url}, HTTPError code {e.code} ")
                self.logger.warning(f"FsF-R1-01MD : Content identifier inaccessible -: {url}, HTTPError code {e.code} ")
                self.logger.warning(
                    f"FsF-R1.3-02D : Content identifier inaccessible -: {url}, HTTPError code {e.code} "
                )
                status = int(e.code)
                redirect_status_list = [int(e.code)]
            except urllib.error.URLError as e:
                status = network_error_status(e)
                self.logger.exception(e.reason)
                self.logger.warning(
                    f"FsF-F3-01M : Content identifier inaccessible -: {url}, URLError reason {e.reason} "
                )
                self.logger.warning(
                    f"FsF-R1-01MD : Content identifier inaccessible -: {url}, URLError reason {e.reason} "
                )
                self.logger.warning(
                    f"FsF-R1.3-02D : Content identifier inaccessible -: {url}, URLError reason {e.reason} "
                )
                redirect_status_list = redirect_handler.status_list
            except Exception as e:
                status = network_error_status(e)
                self.logger.warning("FsF-F3-01M : Content identifier inaccessible -:" + url + " E: " + str(e))
                self.logger.warning("FsF-R1-01MD : Content identifier inaccessible -:" + url + " E: " + str(e))
                self.logger.warning("FsF-R1.3-02D : Content identifier inaccessible -:" + url + " E: " + str(e))
                redirect_status_list = redirect_handler.status_list
            try:
                self.set_data_info(urldict, response, redirect_status_list, tail_fetcher=tail_fetcher)
            except TimeoutError as e:  # while reading the file
                status = network_error_status(e)
                raise
            finally:
                self._log_download(url, status, t_start, response)
                if response is not None:
                    try:
                        response.close()
                    except Exception:
                        pass

    def _fetch_tail(self, opener, url, header, nbytes, timeout):
        """Range request for the last nbytes of a data file: (bytes, total size) or (None, None) if the server
        does not answer with 206 Partial Content (the full file is never downloaded)."""
        response = None
        try:
            request = urllib.request.Request(url, headers=dict(header, Range=f"bytes=-{nbytes}"))
            response = opener.open(request, timeout=timeout)
            content_range = response.headers.get("Content-Range") or ""
            match = re.match(r"bytes\s+(\d+)-(\d+)/(\d+)", content_range)
            if response.getcode() != 206 or not match:
                self.logger.info(f"FsF-R1-01MD : Server does not support range requests, end of file not read -: {url}")
                return None, None
            tail, _ = self._read_limited(response)
            return tail, int(match.group(3))
        except Exception as e:
            self.logger.info(f"FsF-R1-01MD : Could not read the end of the data file -: {url} ({e})")
            return None, None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass

    def set_data_info(self, urldict, response, redirect_status_list=None, tail_fetcher=None):
        if redirect_status_list is None:
            redirect_status_list = []
        fileinfo = {}
        if isinstance(urldict, dict):
            # content type and size on three levels (see mime_helper):
            # claimed_* as given in the metadata, declared_* by the server (HTTP header),
            # detected_content_types / content_size from the content itself
            fileinfo = {
                "url": urldict.get("url"),
                # the data link is the identifier of the data (read as "pid" by the PID evaluator)
                "pid": urldict.get("url"),
                "claimed_content_size": urldict.get("size"),
                "claimed_content_type": urldict.get("type"),
                "claimed_service": urldict.get("service"),
                "claimed_profile": urldict.get("profile"),
                "declared_content_type": None,
                "declared_content_size": None,
                "detected_content_types": [],
                "content_size": 0,
                "truncated": False,
                "is_persistent": False,
                "status_list": redirect_status_list,
            }
            # former names, kept until the evaluators use the new ones
            fileinfo["claimed_size"] = fileinfo["claimed_content_size"]
            fileinfo["claimed_type"] = fileinfo["claimed_content_type"]
            idhelper = IdentifierHelper(urldict.get("url"))
            if idhelper.preferred_schema:
                fileinfo["scheme"] = idhelper.preferred_schema
            if idhelper.is_persistent:
                fileinfo["is_persistent"] = True
            # response related info
            if response:
                file_buffer_object = io.BytesIO()
                rstatus = response.getcode()
                fileinfo["status_code"] = rstatus
                fileinfo["verified"] = False
                if fileinfo.get("status_code") == 200:
                    fileinfo["verified"] = True
                fileinfo["resolved_url"] = response.geturl()
                # per file (self.content_type was shared by all download threads, so the fallback
                # could get the content type of another file)
                # headers: HTTPMessage (case insensitive) or a dict (FTPS)
                header_content_type = None
                raw_content_type = response.headers.get("content-type") or response.headers.get("Content-Type")
                if raw_content_type:
                    header_content_type = raw_content_type.split(";")[0]
                    fileinfo["declared_content_type"] = normalize_content_type(raw_content_type)
                    fileinfo["header_content_type"] = header_content_type  # former name
                raw_content_length = response.headers.get("content-length") or response.headers.get("Content-Length")
                if raw_content_length:
                    declared_size = raw_content_length.split(";")[0]
                    try:
                        declared_size = int(declared_size)
                    except Exception:
                        declared_size = self.max_download_size
                    fileinfo["declared_content_size"] = declared_size
                    fileinfo["header_content_size"] = declared_size  # former name
                content, truncated = self._read_limited(response)
                file_buffer_object.write(content)
                fileinfo["content_size"] = file_buffer_object.getbuffer().nbytes
                fileinfo["truncated"] = truncated
                if fileinfo.get("declared_content_size"):
                    if fileinfo["content_size"] < fileinfo["declared_content_size"]:
                        fileinfo["truncated"] = True
                tail, total_size = None, None
                if (
                    fileinfo["truncated"]
                    and tail_fetcher is not None
                    and content[:4] in (b"PK\x03\x04", b"\xd0\xcf\x11\xe0")
                ):
                    # ZIP and OLE2 have their directory at the end: read the end of the file as well, so that the
                    # files enclosed in a large archive can be listed (see FsF-R1-01MD, FsF-R1.3-02D)
                    tail, total_size = tail_fetcher(self.max_download_size)
                    if tail and total_size and total_size <= len(content) + len(tail):
                        # head and tail overlap: the complete file is known
                        content = content + tail[len(content) - (total_size - len(tail)) :]
                        tail, total_size = None, None
                    if tail:
                        fileinfo["tail_size"] = len(tail)
                if fileinfo["content_size"] > 0:
                    fileinfo.update(
                        self.identify_content(
                            content, urldict.get("url"), header_content_type, tail=tail, total_size=total_size
                        )
                    )
            else:
                if len(fileinfo["status_list"]) > 0:
                    fileinfo["status_code"] = fileinfo["status_list"][-1]
            self.data[urldict.get("url")] = fileinfo
        return fileinfo

    def identify_content(self, content, url, declared_content_type=None, tail=None, total_size=None):
        """File type identification with s-uji and text extraction for text formats (formerly Apache Tika).

        detected_content_types: types the content itself shows (mime_helper.identify_content_types): the type of
        the file first, followed by the types of enclosed files (archives); empty if nothing is proven by the
        content. archive_members gives name, type and size of each enclosed file.

        test_data_content_text: text of text formats for the data content tests. Whether the file is text is decided
        as before from the type identified by s-uji with the file name (CSV ...) and the enclosed files, or the
        declared (header) type if nothing was identified."""
        header_content_type = declared_content_type
        filename = os.path.basename(urllib.parse.urlsplit(str(url or "")).path) or None
        fileinfo = {"detected_content_types": [], "test_data_content_text": ""}
        detected = None
        members = []
        try:
            detected, members = identify_file(content, filename, tail=tail, size=total_size)
        except Exception as e:
            self.logger.warning(f"FsF-R1-01MD : File type identification failed -: {url} ({e})")
        content_types = [detected] if detected else []
        if members:
            fileinfo["archive_members"] = members
            content_types.extend(m["type"] for m in members if m.get("type"))
            self.logger.info(
                f"FsF-R1-01MD : Files found in archive -: {[(m.get('name'), m.get('type')) for m in members]} ({url})"
            )
        try:
            # without file name: the same definition as for the HTTP responses of the RequestHelper
            fileinfo["detected_content_types"] = identify_content_types(content, tail=tail, size=total_size)
        except Exception as e:
            self.logger.debug(f"FsF-R1-01MD : Content type detection failed -: {url} ({e})")
        if not detected and header_content_type:
            # nothing identified: use the response header info (as on Tika failures before)
            content_types = [header_content_type]
        # types for the text extraction only (formerly stored as tika_content_type)
        identified_types = self.extend_mime_type_list(
            list(dict.fromkeys(str(t).split(";")[0].strip() for t in content_types if t))
        )
        if detected:
            self.logger.info(
                f"FsF-R1-01MD : Identified data file type -: {identified_types}, from the content -: "
                f"{fileinfo['detected_content_types']} ({url})"
            )

        # text of text formats for the data content tests; binary formats (NetCDF, HDF, PDF..) give no text
        if any(is_text_mime(t) for t in identified_types):
            text = decode_content(content, header_content_type) or ""
            fileinfo["test_data_content_text"] = re.sub(r"[\r\n\t\s]+", " ", text)
            if fileinfo["test_data_content_text"]:
                self.logger.info(f"FsF-R1-01MD : Succesfully parsed data file(s) -: {url}")
        else:
            self.logger.info(f"FsF-R1-01MD : No text extracted from (binary) data file -: {url}")
        return fileinfo
