# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Are the DATA FILES behind the data links identified correctly?

This goes one step further than the metadata tests: F-UJI downloads the data files given in the
metadata (``harvest_all_data``, at most 1 MB each), identifies them with s-uji (also the files in
archives, s-uji's ``contains``) and the file format evaluator (FsF-R1.3-02D) takes the formats from
there. The test server generates the data files (``data_files.py``); every record (``web/df-*``) has
a landing page with embedded JSON-LD and one data link.

Three test functions per record:

* ``test_data_file``    - the entry in ``fuji.content_identifier``: HTTP status, the content type on its
                          three levels (``claimed_content_type``: given in the metadata;
                          ``declared_content_type``: the Content-Type the server sent;
                          ``detected_content_types``: identified by s-uji from the content, the file's type
                          followed by the types of the files in an archive), the names of the files in an
                          archive (``archive_members``) and ``pid``; the merged metadata must not be
                          changed by the download
* ``test_file_formats`` - the formats the file format evaluator counts (``setFileFormatDict``): the type
                          given in the metadata (trusted also if the content does not verify it, e.g. a
                          login page in between) and the types identified in the content - not the
                          Content-Type of the response, not the file name
* ``test_claimed_type_check`` - how FsF-R1-01M compares the type given in the metadata with the content
                          (``check_claimed_type``: detected, consistent, not_identifiable, contradicts)

Expected types are given as tuples of alternatives: s-uji identifies a CSV file from its content as
``text/plain`` (``detected_content_types`` does not use the file name).

The results depend on s-uji: the tests are skipped if s-uji is not installed (only a test stub).
"""

from __future__ import annotations

import asyncio

import pytest

from fuji_server.evaluators.fair_evaluator_data_content_metadata import FAIREvaluatorDataContentMetadata
from fuji_server.evaluators.fair_evaluator_file_format import FAIREvaluatorFileFormat
from fuji_server.helper import mime_helper

from .conftest import run_harvest

CSV = ("text/csv", "text/plain")
PDF = ("application/pdf",)
NETCDF = ("application/x-netcdf", "application/netcdf")
ZIP = ("application/zip",)
GZIP = ("application/gzip", "application/x-gzip")
DOCX = ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/x-tika-ooxml")
HTML = ("text/html",)
XML = ("application/xml", "text/xml")
JSON = ("application/json", "text/plain")  # without DROID: text/plain

# record -> expectations
#   file:       path of the data file (relative to the landing page)
#   status:     HTTP status of the download (after redirects)
#   claimed:    type given in the metadata (None: no type given)
#   types:      groups of alternatives that must all be among the identified types (detected_content_types)
#   nothing_detected: s-uji identifies nothing in the content (detected_content_types is empty)
#   claim_check: result(s) of FsF-R1-01M's comparison of the claimed type with the content
#   members:    file names that s-uji must list for the archive
#   member_details: per file in the archive: identification method (alternatives) and size
#   truncated:  the download was cut off at the size limit
#   formats:    groups of alternatives the file format evaluator must count
#   not_formats: types the file format evaluator must NOT count
DATA_FILE_CASES = {
    "df-csv": {
        "file": "table.csv",
        "status": 200,
        "claimed": "text/csv",
        "types": [CSV],
        "formats": [CSV],
        # text/plain identified: consistent with a CSV file
        "claim_check": ("detected", "consistent"),
    },
    "df-pdf": {
        "file": "readme.pdf",
        "status": 200,
        "claimed": "application/pdf",
        "types": [PDF],
        "formats": [PDF],
        "claim_check": ("detected",),
    },
    "df-netcdf": {
        "file": "sst.nc",
        "status": 200,
        "claimed": "application/x-netcdf",
        "types": [NETCDF],
        "formats": [NETCDF],
        # application/x-netcdf matches application/netcdf (variant without x- prefix)
        "claim_check": ("detected",),
    },
    "df-zip": {
        "file": "data.zip",
        "status": 200,
        "claimed": "application/zip",
        "types": [ZIP, CSV, PDF],
        "members": {"sst.csv", "readme.pdf"},
        "formats": [CSV, PDF],
        "not_formats": ZIP,
        "claim_check": ("detected",),
    },
    # the server does not support range requests: only the downloaded first MB is read
    "df-zip-large": {
        "file": "data.zip",
        "status": 200,
        "claimed": "application/zip",
        "types": [ZIP, CSV, PDF],
        "members": {"sst.csv", "readme.pdf"},
        "truncated": True,
        "formats": [CSV, PDF],
        "not_formats": ZIP,
        "claim_check": ("detected",),
    },
    # the end of the file (central directory, last entry) is read with a range request
    "df-zip-large-tail": {
        "file": "data.zip",
        "status": 200,
        "claimed": "application/zip",
        "types": [ZIP, CSV, PDF, JSON],
        "members": {"sst.csv", "readme.pdf", "noise.bin", "description.json"},
        # how each file was identified and its size from the ZIP directory: noise.bin lies between the
        # downloaded beginning and end, it is known by its directory entry only
        "member_details": {
            "readme.pdf": {"method": ("signature",)},
            "noise.bin": {"method": ("none", "extension"), "size": 3_000_000},
        },
        "truncated": True,
        "formats": [CSV, PDF, JSON],
        "not_formats": ZIP,
        "claim_check": ("detected",),
    },
    "df-zip-no-extension": {
        "file": "download",
        "status": 200,
        "claimed": None,
        "types": [ZIP, CSV, PDF],
        "members": {"sst.csv", "readme.pdf"},
        "formats": [CSV, PDF],
        "not_formats": ZIP,
        "claim_check": (None,),
    },
    "df-tar-gz": {
        "file": "data.tar.gz",
        "status": 200,
        "claimed": "application/gzip",
        "types": [GZIP, CSV, PDF],
        "formats": [CSV, PDF],
        "not_formats": GZIP,
        "claim_check": ("detected",),
    },
    "df-csv-gz": {
        "file": "table.csv.gz",
        "status": 200,
        "claimed": "application/gzip",
        "types": [GZIP, CSV],
        "formats": [CSV],
        "not_formats": GZIP,
        "claim_check": ("detected",),
    },
    # an OOXML document is a ZIP, but its parts are not data files
    "df-docx": {
        "file": "report.docx",
        "status": 200,
        "claimed": DOCX[0],
        "types": [DOCX],
        "formats": [DOCX],
        "not_formats": XML,
        "claim_check": ("detected",),
    },
    # the server returns a login page instead of the CSV table: the type given in the metadata is trusted
    # by the file format evaluator, but FsF-R1-01M does not verify it; the HTML page is no data format
    "df-login-page": {
        "file": "table.csv",
        "status": 200,
        "claimed": "text/csv",
        "types": [HTML],
        "formats": [("text/csv",)],
        "not_formats": HTML,
        "claim_check": ("contradicts",),
    },
    # nothing to download: only the type given in the metadata is known
    "df-not-found": {
        "file": "missing.csv",
        "status": 404,
        "claimed": "text/csv",
        "formats": [CSV],
        "claim_check": ("not_identifiable",),
    },
    "df-redirect": {
        "file": "old.csv",
        "status": 200,
        "claimed": "text/csv",
        "types": [CSV],
        "formats": [CSV],
        "claim_check": ("detected", "consistent"),
    },
    # no type in the metadata, the server declares application/x-netcdf for sst.nc, the content is unknown:
    # neither the Content-Type of the response nor the file name count as format
    "df-header-only": {
        "file": "sst.nc",
        "status": 200,
        "claimed": None,
        "nothing_detected": True,
        "not_formats": NETCDF,
        "claim_check": (None,),
    },
}


def _real_suji() -> bool:
    return hasattr(mime_helper.FILE_MATCHER, "CONTAINER_PUIDS")


def _types(values) -> set[str]:
    return {str(v).split(";")[0].strip().lower() for v in values or []}


@pytest.fixture(scope="session")
def data_harvested(fuji_test_server):
    """record -> (url of the data file, FAIRCheck after harvest_all_data, requests of the data harvest),
    harvested once per session."""
    cache = {}

    def get(record):
        if record not in cache:
            result = run_harvest(fuji_test_server, record)
            assert result.error is None, f"{record}: metadata harvesting failed: {result.error}"
            fuji_test_server.clear_log()
            asyncio.run(result.check.harvest_all_data())
            url = result.url + DATA_FILE_CASES[record]["file"]
            cache[record] = (url, result.check, fuji_test_server.requests_for(record))
        return cache[record]

    return get


def _served_content_type(requests, record):
    """Content-Type of the data file response (status 200, after redirects), without parameters."""
    served = [r for r in requests if r.status == 200 and r.path.startswith(f"/{record}/") and r.path != f"/{record}/"]
    return _types([served[-1].content_type]).pop() if served and served[-1].content_type else None


def _skip_without_suji(case):
    if not _real_suji():
        pytest.skip("s-uji is not installed (only a test stub)")


@pytest.mark.parametrize("record", list(DATA_FILE_CASES))
def test_data_file(data_harvested, record):
    case = DATA_FILE_CASES[record]
    _skip_without_suji(case)
    url, check, requests = data_harvested(record)
    entry = check.content_identifier.get(url)
    assert entry is not None, f"{record}: {url} not in content_identifier: {list(check.content_identifier)}"
    problems = []
    status = entry.get("status_code")
    if status != case["status"]:
        problems.append(f"status {status!r}, expected {case['status']}")
    if (entry.get("claimed_content_type") or None) != case["claimed"]:
        problems.append(f"claimed_content_type {entry.get('claimed_content_type')!r}, expected {case['claimed']!r}")
    # the Content-Type of the response, as the test server sent it
    served = _served_content_type(requests, record) if status == 200 else None
    if (entry.get("declared_content_type") or None) != served:
        problems.append(f"declared_content_type {entry.get('declared_content_type')!r}, the server sent {served!r}")
    if "tika_content_type" in entry:
        problems.append("tika_content_type still present (renamed to detected_content_types)")
    detected = entry.get("detected_content_types")
    if not isinstance(detected, list):
        problems.append(f"detected_content_types {detected!r} is no list")
    identified = _types(detected)
    for group in case.get("types", []):
        if not identified & set(group):
            problems.append(f"none of {group} identified")
    if case.get("nothing_detected") and identified:
        problems.append(f"nothing expected to be identified in the content, but {sorted(identified)}")
    members = {str(m.get("name")).split("/")[-1] for m in entry.get("archive_members") or []}
    if case.get("members") and not case["members"] <= members:
        problems.append(f"archive members {sorted(case['members'] - members)} not listed")
    by_name = {str(m.get("name")).split("/")[-1]: m for m in entry.get("archive_members") or []}
    for name, details in case.get("member_details", {}).items():
        member = by_name.get(name) or {}
        if "method" in details and member.get("method") not in details["method"]:
            problems.append(f"{name}: identified by {member.get('method')!r}, expected one of {details['method']}")
        if "size" in details and member.get("size") != details["size"]:
            problems.append(f"{name}: size {member.get('size')!r}, expected {details['size']}")
    if "truncated" in case and bool(entry.get("truncated")) != case["truncated"]:
        problems.append(f"truncated {entry.get('truncated')!r}, expected {case['truncated']}")
    if entry.get("pid") != url:
        problems.append(f"pid {entry.get('pid')!r}, expected the data link")
    # the download must not change the harvested metadata
    changed = [c for c in check.metadata_merged.get("object_content_identifier") or [] if "trust" in c]
    if changed:
        problems.append(f"metadata_merged changed by the data harvest: {changed}")
    if problems:
        shown = {
            k: entry.get(k)
            for k in (
                "status_code",
                "claimed_content_type",
                "declared_content_type",
                "detected_content_types",
                "archive_members",
                "truncated",
                "content_size",
            )
        }
        pytest.fail(f"{record}: {'; '.join(problems)}\n\ncontent_identifier entry: {shown}", pytrace=False)


@pytest.mark.parametrize("record", list(DATA_FILE_CASES))
def test_file_formats(data_harvested, record):
    case = DATA_FILE_CASES[record]
    _skip_without_suji(case)
    _url, check, _requests = data_harvested(record)
    evaluator = FAIREvaluatorFileFormat(check)
    formats = _types(evaluator.setFileFormatDict())
    problems = [f"none of {group} counted" for group in case.get("formats", []) if not formats & set(group)]
    wrong = formats & set(case.get("not_formats", ()))
    if wrong:
        problems.append(f"{sorted(wrong)} must not be counted")
    if problems:
        pytest.fail(f"{record}: {'; '.join(problems)}; counted: {sorted(formats)}", pytrace=False)


@pytest.mark.parametrize("record", [r for r, c in DATA_FILE_CASES.items() if "claim_check" in c])
def test_claimed_type_check(data_harvested, record):
    """FsF-R1-01M: the type given in the metadata is verified by the content only (not by the Content-Type
    of the response): identified in the content, consistent with a generic identification (CSV as
    text/plain), not identifiable (nothing downloaded or unknown format) or contradicted (login page)."""
    case = DATA_FILE_CASES[record]
    _skip_without_suji(case)
    url, check, _requests = data_harvested(record)
    entry = check.content_identifier.get(url) or {}
    evaluator = FAIREvaluatorDataContentMetadata(check)
    claimed = evaluator.normalize_claimed_type(entry.get("claimed_content_type"))
    result = evaluator.check_claimed_type(claimed, entry.get("detected_content_types") or [])
    if result not in case["claim_check"]:
        pytest.fail(
            f"{record}: claimed type {claimed!r} -> {result!r}, expected one of {case['claim_check']}; "
            f"detected {entry.get('detected_content_types')!r}, declared {entry.get('declared_content_type')!r}",
            pytrace=False,
        )
