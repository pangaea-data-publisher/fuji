# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Evaluators using the content types of the data files (claimed, declared, detected).

* FsF-R1-01M (``FAIREvaluatorDataContentMetadata.check_claimed_type``): the type given in the metadata is
  verified by the content only, not by the Content-Type of the response
* FsF-R1.3-02D (``FAIREvaluatorFileFormat.setFileFormatDict``): the formats are the type given in the metadata
  (trusted also if the content does not verify it) and the types identified in the content; the Content-Type
  of the response and the file name are not used

The evaluators are created without a FAIRCheck (``__new__``); the methods tested need only the data files.
"""

from __future__ import annotations

import logging
import mimetypes
from types import SimpleNamespace

import pytest

from fuji_server.evaluators.fair_evaluator_data_content_metadata import FAIREvaluatorDataContentMetadata
from fuji_server.evaluators.fair_evaluator_file_format import FAIREvaluatorFileFormat

LOGGER = logging.getLogger(__name__)


@pytest.fixture
def data_content():
    evaluator = FAIREvaluatorDataContentMetadata.__new__(FAIREvaluatorDataContentMetadata)
    evaluator.logger = LOGGER
    evaluator.metric_identifier = "FsF-R1-01M"
    return evaluator


def _file_format(data_files=None, metadata_links=None):
    evaluator = FAIREvaluatorFileFormat.__new__(FAIREvaluatorFileFormat)
    evaluator.logger = LOGGER
    evaluator.metric_identifier = "FsF-R1.3-02D"
    content_identifier = {f["url"]: f for f in data_files or []}
    evaluator.fuji = SimpleNamespace(
        content_identifier=content_identifier,
        metadata_merged={"object_content_identifier": metadata_links or []},
        ARCHIVE_MIMETYPES=["application/zip", "application/gzip", "application/x-tar"],
    )
    return evaluator


# --------------------------------------------------------------------------- FsF-R1-01M
@pytest.mark.parametrize(
    ("claimed", "detected", "result"),
    [
        ("text/csv", ["text/csv"], "detected"),
        ("application/x-netcdf", ["application/netcdf"], "detected"),  # variant without x- prefix
        ("application/netcdf", ["application/x-netcdf"], "detected"),
        ("application/zip", ["application/zip", "text/csv"], "detected"),
        ("text/csv", ["application/zip", "text/csv"], "detected"),  # a file in the archive
        # generic identification which fits the claimed type
        ("text/csv", ["text/plain"], "consistent"),
        ("text/tab-separated-values", ["text/plain"], "consistent"),
        ("application/csv", ["text/plain"], "consistent"),
        ("application/geo+json", ["application/json"], "consistent"),
        ("application/vnd.iso19139.metadata+xml", ["application/xml"], "consistent"),
        # nothing identified: not verifiable (the Content-Type of the response does not count)
        ("application/x-foo", [], "not_identifiable"),
        # something else
        ("text/csv", ["text/html"], "contradicts"),
        ("application/xml", ["text/html"], "contradicts"),
        ("application/json", ["text/plain"], "contradicts"),  # s-uji identifies JSON, plain text is no JSON
        ("application/pdf", ["application/zip"], "contradicts"),
        (None, ["text/csv"], None),
    ],
)
def test_check_claimed_type(data_content, claimed, detected, result):
    assert data_content.check_claimed_type(claimed, detected) == result


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("text/csv", "text/csv"),
        ("Text/CSV; charset=utf-8", "text/csv"),
        ("https://www.iana.org/assignments/media-types/text/csv", "text/csv"),
        (["text/csv", "application/pdf"], "text/csv"),
        # format names and extensions via mimetypes (on Windows from the registry, e.g. .csv as Excel type)
        ("CSV", mimetypes.guess_type("file.csv")[0]),
        (".nc", mimetypes.guess_type("file.nc")[0]),
        (None, None),
        ("", None),
    ],
)
def test_normalize_claimed_type(value, expected):
    assert FAIREvaluatorDataContentMetadata.normalize_claimed_type(value) == expected


# --------------------------------------------------------------------------- FsF-R1.3-02D
def _file(url, claimed=None, declared=None, detected=(), **extra):
    return {
        "url": url,
        "claimed_content_type": claimed,
        "declared_content_type": declared,
        "detected_content_types": list(detected),
        "content_size": 100 if detected else 0,
        **extra,
    }


@pytest.mark.parametrize(
    ("data_file", "formats"),
    [
        # the claimed CSV: text/plain identified by s-uji is no additional format
        (_file("https://e.org/a.csv", "text/csv", "text/csv", ["text/plain"]), {"text/csv"}),
        # a login page instead of the CSV: the claimed type is trusted, HTML is no data format of the file
        (_file("https://e.org/a.csv", "text/csv", "text/html", ["text/html"]), {"text/csv"}),
        # claimed and identified
        (
            _file("https://e.org/d.nc", "application/x-netcdf", None, ["application/netcdf"]),
            {"application/x-netcdf", "application/netcdf"},
        ),
        # identified only, also as variant without x- prefix
        (
            _file("https://e.org/d.nc", None, None, ["application/x-netcdf"]),
            {"application/x-netcdf", "application/netcdf"},
        ),
        # the Content-Type of the response and the file name do not count
        (_file("https://e.org/d.nc", None, "application/x-netcdf", []), set()),
        (_file("https://e.org/data.csv", None, "text/csv", []), set()),
        # nothing could be downloaded: the claimed type
        (_file("https://e.org/missing.csv", "text/csv", None, [], status_code=404), {"text/csv"}),
        # an archive: the formats of the files in it, not the archive format
        (
            _file(
                "https://e.org/a.zip",
                "application/zip",
                "application/zip",
                ["application/zip", "application/pdf", "text/csv"],
            ),
            {"application/pdf", "text/csv"},
        ),
        # an archive whose content could not be identified: the claimed type is trusted
        (_file("https://e.org/a.zip", "application/zip", None, []), {"application/zip"}),
        (_file("https://e.org/a.zip", "application/zip", None, ["application/zip"]), {"application/zip"}),
    ],
)
def test_file_formats(data_file, formats):
    assert set(_file_format([data_file]).setFileFormatDict()) == formats


def test_file_formats_of_data_links_not_retrieved():
    """Without downloaded data the data links of the metadata count with their type."""
    evaluator = _file_format(
        metadata_links=[{"url": "https://e.org/a.csv", "type": "text/csv"}, {"url": "https://e.org/b"}]
    )
    assert set(evaluator.setFileFormatDict()) == {"text/csv"}
