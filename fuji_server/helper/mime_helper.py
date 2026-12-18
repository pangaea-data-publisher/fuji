# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

# fuji_server/helper/mime_helper.py
import re
import threading

from s_uji import FileMatcher

FILE_MATCHER = FileMatcher.cached()  # loaded once, when this module is imported
_lock = threading.Lock()  # FileMatcher is not thread-safe


HEAD_SIZE = 65536

# Content types on three levels (also used by RequestHelper and DataHarvester):
#   claimed_content_type    the type a metadata record or typed link states
#   declared_content_type   the Content-Type header of the HTTP response (without parameters)
#   detected_content_types  the types the content itself shows (identify_content_types): a list, the type of the
#                           object first, then the types of the files enclosed in it (archives), no duplicates

# s-uji methods which are proven by the content; "extension", "extension-glob", "extension-refine" (file name)
# and "none" do not count as detected
CONTENT_METHODS = {"signature", "xml-root", "container", "text"}
# results of s-uji which say nothing about the format
PLACEHOLDER_TYPES = {"application/octet-stream", "application/x-zerosize"}
# declared types which do not state a syntax family: they never contradict the content
TYPES_WITHOUT_FAMILY = {None, "", "text/plain", "application/octet-stream", "binary/octet-stream"}
# declared types which are too generic to tell the format (the detected type is more specific)
GENERIC_TYPES = TYPES_WITHOUT_FAMILY | {"application/xml", "text/xml", "application/json", "text/json"}
RDF_TEXT_TYPES = {
    "text/turtle",
    "text/ttl",
    "application/turtle",
    "application/x-turtle",
    "text/n3",
    "text/rdf+n3",
    "application/rdf+n3",
    "application/n-triples",
    "application/n-quads",
    "application/trig",
}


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


def _identify_record(data, filename=None, tail=None, size=None):
    """s-uji record of the data, see identify_file()."""
    if tail and size:
        return _identify(data + tail, filename, size=size, head_len=len(data))
    rec = _identify(data[:HEAD_SIZE], filename)
    if len(data) > HEAD_SIZE and _is_container(rec):
        rec = _identify(data, filename)
    return rec


def identify_file(data, filename=None, tail=None, size=None):
    """MIME type of the data and the files enclosed in it (archives): (mime, [{"name", "type", "size"}]).

    The first HEAD_SIZE bytes are identified first; if s-uji finds a container (ZIP, GZIP, TAR, OLE2) there, the
    complete downloaded data is identified again, so that s-uji can list all enclosed files it contains
    (a ZIP has its directory at the end; a ZIP cut off by the download limit is read through its local headers).

    tail, size: the last bytes of a file of `size` bytes whose beginning is `data` (a download cut off by the size
    limit plus the end fetched separately): s-uji then reads containers (ZIP, OLE2) through their directory at the
    end and lists all enclosed files."""
    rec = _identify_record(data, filename, tail, size)
    return _first_mime(rec), _contained(rec.get("details"))


def identify_mime(data, filename=None):
    return _first_mime(_identify(data[:HEAD_SIZE], filename))


def normalize_content_type(value):
    """'Application/XML; charset=utf-8' -> 'application/xml', None for empty values."""
    value = str(value or "").split(";", 1)[0].strip().lower()
    return value or None


_PUID = re.compile(r"^(?:x-)?fmt/\d+$")  # PRONOM PUID (the type of a member without MIME type)


def _mime_identifier(identifiers):
    """First MIME type of an identifiers list (identifiers[0] is a PRONOM PUID if the best match has no MIME type)."""
    for identifier in identifiers or []:
        if isinstance(identifier, dict) and identifier.get("scheme") == "MIME" and identifier.get("value"):
            return identifier["value"]
    return None


def identify_content_types(data, tail=None, size=None):
    """Content types the data itself shows (detected_content_types): [type of the data, types of enclosed files].

    Only the content counts: s-uji is called without file name, and a best match found by file name only
    (methods "extension...") or a placeholder (application/octet-stream, application/x-zerosize) gives [].
    Enclosed files (archives) follow the type of the archive, whatever method s-uji used for them (names in the
    archive directory are part of the content). No duplicates, MIME types only, without parameters.
    tail, size: see identify_file()."""
    if not data:
        return []
    rec = _identify_record(data, None, tail, size)
    details = rec.get("details") or []
    best = details[0] if details and isinstance(details[0], dict) else {}
    mime = normalize_content_type(_mime_identifier(rec.get("identifiers")))
    if best.get("method") not in CONTENT_METHODS or not mime or mime in PLACEHOLDER_TYPES:
        return []
    types = [mime]
    for member in _contained(details):
        member_mime = normalize_content_type(member.get("type"))
        if not member_mime or member_mime in PLACEHOLDER_TYPES or _PUID.match(member_mime):
            continue
        if member_mime not in types:
            types.append(member_mime)
    return types


def content_type_family(mime_type):
    """Syntax family of a mime type: html, json, xml, rdf-text or the type itself."""
    m = normalize_content_type(mime_type)
    if not m:
        return None
    if "html" in m:
        return "html"
    if "json" in m:
        return "json"
    if m in RDF_TEXT_TYPES:
        return "rdf-text"
    if m.endswith("/xml") or m.endswith("+xml"):
        return "xml"
    return m


def is_content_type_conflict(declared, detected):
    """True if the declared type contradicts the detected type (other syntax family), e.g. an HTML error page
    sent as application/json. A generic type of the same family is no conflict (RDF/XML sent as application/xml);
    types without a family (none, text/plain, octet-stream) never conflict, neither declared nor detected
    (s-uji detects CSV and other plain text formats as text/plain)."""
    declared = normalize_content_type(declared)
    detected = normalize_content_type(detected)
    if declared in TYPES_WITHOUT_FAMILY or detected in TYPES_WITHOUT_FAMILY:
        return False
    return content_type_family(declared) != content_type_family(detected)
