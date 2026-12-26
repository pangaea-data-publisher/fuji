# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""DataHarvester: content type and size of a data file on three levels.

* claimed_content_type / claimed_content_size: given in the metadata (the data link)
* declared_content_type / declared_content_size: Content-Type / Content-Length of the response
* detected_content_types / content_size: identified by s-uji from the content / the bytes read

The former names claimed_type, claimed_size, header_content_type and header_content_size are still written
(same values); tika_content_type is renamed to detected_content_types and no longer written.
"""

from __future__ import annotations

import email.message
import io
import logging
import zipfile

import pytest

from fuji_server.harvester.data_harvester import DataHarvester
from fuji_server.helper import mime_helper

needs_suji = pytest.mark.skipif(
    not hasattr(mime_helper.FILE_MATCHER, "CONTAINER_PUIDS"), reason="s-uji is not installed (only a test stub)"
)

CSV = b"time,sea_surface_temperature\n2023-01-01T00:00:00Z,10.1\n2023-01-02T00:00:00Z,10.2\n"
HTML = b"<!DOCTYPE html><html><head><title>Login</title></head><body><form>login</form></body></html>"


class _Response:
    """Minimal urllib response as DataHarvester.set_data_info() reads it."""

    def __init__(self, body, content_type=None, content_length=None, url="https://example.org/data.csv"):
        self.headers = email.message.Message()
        if content_type:
            self.headers["Content-Type"] = content_type
        self.headers["Content-Length"] = str(len(body) if content_length is None else content_length)
        self._body, self._url = io.BytesIO(body), url

    def read1(self, n):
        return self._body.read(n)

    read = read1

    def getcode(self):
        return 200

    def geturl(self):
        return self._url

    def close(self):
        pass


def _info(urldict, body, content_type=None, content_length=None):
    harvester = DataHarvester([], logging.getLogger(__name__))
    return harvester.set_data_info(dict(urldict), _Response(body, content_type, content_length, urldict["url"]))


def test_three_levels_and_former_names():
    info = _info(
        {"url": "https://example.org/data.csv", "type": "text/csv", "size": "92"}, CSV, "Text/CSV; charset=utf-8"
    )
    assert info["claimed_content_type"] == "text/csv"
    assert info["claimed_content_size"] == "92"  # as given in the metadata
    assert info["declared_content_type"] == "text/csv"  # normalised: lower case, no parameters
    assert info["declared_content_size"] == len(CSV)
    assert info["content_size"] == len(CSV)
    assert isinstance(info["detected_content_types"], list)
    # former names, unchanged values
    assert info["claimed_type"] == "text/csv"
    assert info["claimed_size"] == "92"
    assert info["header_content_type"] == "Text/CSV"
    assert info["header_content_size"] == len(CSV)
    assert "tika_content_type" not in info


def test_no_type_given():
    info = _info({"url": "https://example.org/data.bin"}, b"\x00\x01\x02", None)
    assert info["claimed_content_type"] is None
    assert info["declared_content_type"] is None


@needs_suji
def test_detected_from_the_content_only():
    """A login page instead of the CSV file: detected as HTML, whatever the metadata and the header say."""
    info = _info({"url": "https://example.org/data.csv", "type": "text/csv"}, HTML, "text/csv")
    assert info["detected_content_types"][:1] == ["text/html"]
    assert info["declared_content_type"] == "text/csv"
    assert info["claimed_content_type"] == "text/csv"


@needs_suji
def test_detected_ignores_the_file_name():
    """CSV is plain text by its content; the extension .csv does not make it text/csv."""
    info = _info({"url": "https://example.org/data.csv"}, CSV, "application/octet-stream")
    assert info["detected_content_types"] == ["text/plain"]


@needs_suji
def test_detected_lists_archive_members():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("data/table.csv", CSV)
        zf.writestr("doc/readme.pdf", b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n%%EOF\n")
    info = _info(
        {"url": "https://example.org/data.zip", "type": "application/zip"}, buffer.getvalue(), "application/zip"
    )
    assert info["detected_content_types"][0] == "application/zip"
    assert {"application/pdf", "text/csv"} <= set(info["detected_content_types"])
    assert {m["name"].split("/")[-1] for m in info["archive_members"]} == {"table.csv", "readme.pdf"}


@needs_suji
def test_nothing_detected_in_unknown_content():
    info = _info({"url": "https://example.org/sst.nc"}, b"FUJI" + bytes(range(256)) * 8, "application/x-netcdf")
    assert info["detected_content_types"] == []
    assert info["declared_content_type"] == "application/x-netcdf"
