# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Data files for the data file tests, generated in memory (deterministic, no binary files in the repository).

The server serves them for records whose ``_record.json`` has ``"generated_files": {path: generator name}``.
"""

from __future__ import annotations

import gzip
import io
import random
import struct
import tarfile
import zipfile
from functools import cache

ZIP_DATE = (2024, 1, 3, 0, 0, 0)  # fixed timestamps: the same bytes in every run


def csv_table() -> bytes:
    rows = ["time,latitude,longitude,sea_surface_temperature"]
    for day in range(1, 61):
        rows.append(f"2023-{1 + (day - 1) // 30:02d}-{1 + (day - 1) % 30:02d}T00:00:00Z,54.2,7.9,{10 + day / 10:.1f}")
    return ("\n".join(rows) + "\n").encode()


def pdf_document() -> bytes:
    """A minimal valid PDF (one empty page)."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % number + obj + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref))
    return out.getvalue()


def netcdf_classic() -> bytes:
    """A minimal NetCDF classic file: one dimension 'time' (3), one variable 'sst' (float)."""

    def name(text: str) -> bytes:
        raw = text.encode()
        return struct.pack(">I", len(raw)) + raw + b"\0" * (-len(raw) % 4)

    NC_DIMENSION, NC_VARIABLE, NC_FLOAT = 10, 11, 5
    header = b"CDF\x01" + struct.pack(">I", 0)  # magic, numrecs
    header += struct.pack(">II", NC_DIMENSION, 1) + name("time") + struct.pack(">I", 3)
    header += struct.pack(">II", 0, 0)  # no global attributes
    var = name("sst") + struct.pack(">I", 1) + struct.pack(">I", 0)  # one dimension: time
    var += struct.pack(">II", 0, 0)  # no attributes
    var += struct.pack(">I", NC_FLOAT) + struct.pack(">I", 12)  # type, vsize
    begin_offset = len(header) + 8 + len(var) + 4
    header += struct.pack(">II", NC_VARIABLE, 1) + var + struct.pack(">I", begin_offset)
    return header + struct.pack(">fff", 10.1, 10.2, 10.3)


def _zip(entries: list[tuple[str, bytes, int]]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        for name, data, method in entries:
            info = zipfile.ZipInfo(name, ZIP_DATE)
            info.compress_type = method
            zf.writestr(info, data)
    return out.getvalue()


def zip_small() -> bytes:
    """ZIP with a CSV table and a PDF document."""
    return _zip(
        [("data/sst.csv", csv_table(), zipfile.ZIP_DEFLATED), ("doc/readme.pdf", pdf_document(), zipfile.ZIP_DEFLATED)]
    )


@cache
def zip_large() -> bytes:
    """ZIP larger than F-UJI's download limit (1 MB): CSV and PDF first, then 3 MB of (incompressible) data.
    The download is cut off, the central directory at the end is missing."""
    noise = random.Random(4711).randbytes(3_000_000)
    return _zip(
        [
            ("data/sst.csv", csv_table(), zipfile.ZIP_DEFLATED),
            ("doc/readme.pdf", pdf_document(), zipfile.ZIP_DEFLATED),
            ("raw/noise.bin", noise, zipfile.ZIP_STORED),
        ]
    )


@cache
def zip_large_tail() -> bytes:
    """Like zip_large, with one more file after the 3 MB: only readable through the end of the file."""
    noise = random.Random(4711).randbytes(3_000_000)
    return _zip(
        [
            ("data/sst.csv", csv_table(), zipfile.ZIP_DEFLATED),
            ("doc/readme.pdf", pdf_document(), zipfile.ZIP_DEFLATED),
            ("raw/noise.bin", noise, zipfile.ZIP_STORED),
            (
                "meta/description.json",
                b'{"title": "F-UJI test data", "variables": ["sea_surface_temperature"]}',
                zipfile.ZIP_DEFLATED,
            ),
        ]
    )


def tar_gz() -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz", format=tarfile.USTAR_FORMAT) as tf:
        for name, data in (("data/sst.csv", csv_table()), ("doc/readme.pdf", pdf_document())):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mtime = 1704240000
            tf.addfile(info, io.BytesIO(data))
    # gzip header without time stamp
    raw = out.getvalue()
    return gzip.compress(gzip.decompress(raw), mtime=0)


def csv_gz() -> bytes:
    return gzip.compress(csv_table(), mtime=0)


def docx() -> bytes:
    """A minimal Word document (OOXML): a ZIP, but one file format, not an archive of files."""
    content_types = (
        b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        b'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        b'<Default Extension="xml" ContentType="application/xml"/>'
        b'<Override PartName="/word/document.xml" '
        b'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        b"</Types>"
    )
    rels = (
        b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        b'<Relationship Id="rId1" '
        b'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        b'Target="word/document.xml"/></Relationships>'
    )
    document = (
        b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        b"<w:body><w:p><w:r><w:t>F-UJI test document</w:t></w:r></w:p></w:body></w:document>"
    )
    return _zip(
        [
            ("[Content_Types].xml", content_types, zipfile.ZIP_DEFLATED),
            ("_rels/.rels", rels, zipfile.ZIP_DEFLATED),
            ("word/document.xml", document, zipfile.ZIP_DEFLATED),
        ]
    )


def unknown_binary() -> bytes:
    """Binary data of no known format (deterministic noise): s-uji identifies nothing."""
    return b"FUJI" + random.Random(4712).randbytes(4092)


def login_page() -> bytes:
    """What many repositories return instead of a restricted file."""
    return (
        b'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Login</title></head>'
        b'<body><h1>Please log in</h1><form method="post" action="/login">'
        b'<input name="user"><input name="password" type="password"><button>Log in</button>'
        b"</form></body></html>"
    )


GENERATORS = {
    "csv": csv_table,
    "pdf": pdf_document,
    "netcdf": netcdf_classic,
    "zip_small": zip_small,
    "zip_large": zip_large,
    "zip_large_tail": zip_large_tail,
    "tar_gz": tar_gz,
    "csv_gz": csv_gz,
    "docx": docx,
    "login_page": login_page,
    "unknown_binary": unknown_binary,
}


def generate(name: str) -> bytes:
    return GENERATORS[name]()
