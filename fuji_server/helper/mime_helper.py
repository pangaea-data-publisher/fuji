# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

# fuji_server/helper/mime_helper.py
import threading

from s_uji import FileMatcher

FILE_MATCHER = FileMatcher.cached()  # loaded once, when this module is imported
_lock = threading.Lock()  # FileMatcher is not thread-safe


HEAD_SIZE = 65536


def _first_mime(rec):
    ids = (rec.get("identifiers") or []) if isinstance(rec, dict) else []
    return ids[0].get("value") if ids and isinstance(ids[0], dict) else None


def _is_container(rec):
    """s-uji found a container format (ZIP, GZIP, TAR, OLE2) among the matches."""
    return any(
        d.get("puid") in getattr(FILE_MATCHER, "CONTAINER_PUIDS", {})
        for d in rec.get("details") or []
        if isinstance(d, dict)
    )


def _contained(matches, depth=0):
    """Files in a container as reported by s-uji: the container match in the record's "details" has a "contains"
    list of the matches of the enclosed files ({"file", "size", "mime", "puid", ...}; a generic ZIP, GZIP or TAR,
    for which no container signature matched). Nested containers are followed.
    Returns [{"name", "type", "size", "method"}]; type is the preferred MIME type (as identifiers[0] of a record)."""
    members = []
    for match in matches or []:
        for child in (match.get("contains") or []) if isinstance(match, dict) else []:
            if not isinstance(child, dict):
                continue
            ids = FILE_MATCHER.identifiers_of(child)
            members.append(
                {
                    "name": child.get("file") or None,
                    "type": ids[0]["value"] if ids else None,
                    # size given by the container (ZIP directory, TAR header), else the number of bytes read
                    "size": child.get("entry_size", child.get("size")),
                    # how s-uji identified the file: "signature", "xml-root", "container" (proven by the content) or
                    # "extension", "extension-glob", "extension-refine", "text", "empty", "none" (only from
                    # the name, plain text or no format found)
                    "method": child.get("method"),
                }
            )
            if depth < 5:
                members.extend(_contained([child], depth + 1))
    return members


def _identify(data, filename=None, **kw):
    with _lock:
        return FILE_MATCHER.identify(data, filename, **kw) or {}


def identify_file(data, filename=None, tail=None, size=None):
    """MIME type of the data and the files enclosed in it (archives): (mime, [{"name", "type", "size"}]).

    The first HEAD_SIZE bytes are identified first; if s-uji finds a container (ZIP, GZIP, TAR, OLE2) there, the
    complete downloaded data is identified again, so that s-uji can list all enclosed files it contains
    (a ZIP has its directory at the end; a ZIP cut off by the download limit is read through its local headers).

    tail, size: the last bytes of a file of `size` bytes whose beginning is `data` (a download cut off by the size
    limit plus the end fetched separately): s-uji then reads containers (ZIP, OLE2) through their directory at the
    end and lists all enclosed files."""
    if tail and size:
        rec = _identify(data + tail, filename, size=size, head_len=len(data))
        return _first_mime(rec), _contained(rec.get("details"))
    rec = _identify(data[:HEAD_SIZE], filename)
    if len(data) > HEAD_SIZE and _is_container(rec):
        rec = _identify(data, filename)
    return _first_mime(rec), _contained(rec.get("details"))


def identify_mime(data, filename=None):
    return _first_mime(_identify(data[:HEAD_SIZE], filename))
