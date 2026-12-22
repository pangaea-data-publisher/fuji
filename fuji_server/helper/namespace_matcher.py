# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Assigns namespace and schema URIs to registered entries (metadata standards, vocabularies).

Entries are registered with a URI and a value. Lookup order:

1. exact: the normalised URI equals a registered URI
2. prefix: a registered URI (added with prefix=True) is a prefix of the URI, ending at a
   segment boundary ('/' or '#' for URLs, ':' for URNs and similar); the longest prefix wins.
   A bare host is never used as prefix, only exactly
3. pattern: a registered URI containing '$1' (like 'uri_format' of identifiers.org entries):
   the part before '$1' is a prefix of the URI, the part after '$1' (if any) ends it, and
   something is in between; optionally this variable part has to match a regular expression
   (re.search, so anchors ^...$ make it a full match)

Normalisation: surrounding whitespace and trailing '#' or '/' are removed, http and https are
treated alike, the host is compared case-insensitively and without a leading 'www.'.
"""

from __future__ import annotations

import re
import urllib.parse
from typing import NamedTuple

_URL_SCHEMES = ("http", "https", "ftp")


class NamespaceMatch(NamedTuple):
    value: object  # the value registered with the URI (e.g. the id of a metadata standard)
    rule: str  # "exact", "prefix" or "pattern"
    matched: str  # the registered URI which matched


class _Node:
    __slots__ = ("children", "patterns", "prefix")

    def __init__(self):
        self.children = {}
        self.prefix = None  # (value, registered uri) if a prefix entry ends here
        self.patterns = []  # [(rest prefix, suffix, compiled regex or None, value, registered uri)]


def _split(uri):
    """Normalised segments of a URI: [root, segment, ...]; root is the host for URLs. [] if it is malformed."""
    uri = str(uri).strip()
    if not uri:
        return []
    try:
        parts = urllib.parse.urlsplit(uri)
    except ValueError:  # malformed URL found in metadata, e.g. "http://[example.org/x" (Invalid IPv6 URL)
        return []
    scheme = parts.scheme.lower()
    if parts.netloc:
        host = parts.netloc.lower()
        host = host.removeprefix("www.")
        root = host if scheme in _URL_SCHEMES else f"{scheme}://{host}"
        path = parts.path
        if parts.query:
            path += "?" + parts.query
        elif uri.split("#", 1)[0].endswith("?"):
            path += "?"  # e.g. the fixed part of .../rnashow.pl?$1
        segments = [root] + [s for s in path.rstrip("/").split("/") if s]
        # '#' separates segments too: http://www.w3.org/ns/dcat#Dataset -> [w3.org, ns, dcat, Dataset]
        if parts.fragment:
            segments += [s for s in parts.fragment.rstrip("/").split("/") if s]
        return segments
    # URNs and similar (urn:isbn:..., ddi:codebook:2_5): ':' separates the segments
    segments = [s for s in uri.rstrip("#/").split(":") if s]
    if segments:
        segments[0] = segments[0].lower()
    return segments


def normalize(uri):
    """Normalised form of a URI as used for exact comparison."""
    return "/".join(_split(uri))


class NamespaceMatcher:
    def __init__(self):
        self._exact = {}
        self._root = _Node()
        # URIs registered for different values: (normalised uri, first value, other value)
        self.conflicts = []

    def __len__(self):
        return len(self._exact)

    def add(self, uri, value, prefix=False, regex=None):
        """Register uri for value. prefix=True: also URIs below uri match. A '$1' in uri marks the
        variable part (regex: optional regular expression the variable part has to match)."""
        if not uri or not str(uri).strip():
            return
        uri = str(uri).strip()
        if "$1" in uri:
            self._add_pattern(uri, value, regex)
            return
        key = normalize(uri)
        if not key:
            return
        known = self._exact.get(key)
        if known is not None and known[0] != value:
            self.conflicts.append((key, known[0], value))
        else:
            self._exact[key] = (value, uri)
        segments = _split(uri)
        # a prefix needs at least one segment below the host: a bare host (often a project homepage given
        # as namespace) would claim every URI of that host, e.g. vocabulary terms used as values
        if prefix and len(segments) > 1:
            node = self._root
            for segment in segments:
                node = node.children.setdefault(segment, _Node())
            if node.prefix is None:
                node.prefix = (value, uri)
            elif node.prefix[0] != value and (key, node.prefix[0], value) not in self.conflicts:
                self.conflicts.append((key, node.prefix[0], value))

    def _add_pattern(self, uri, value, regex):
        fixed, suffix = uri.split("$1", 1)
        is_url = bool(urllib.parse.urlsplit(fixed.strip()).netloc)
        # the variable part is compared with the segments joined by '/' (URLs, '#' included) or ':'
        suffix = suffix.replace("#", "/").rstrip("/") if is_url else suffix
        # the fixed part: complete segments go into the trie, an incomplete last segment is kept as rest prefix
        # (':' only ends a segment in URNs, in URLs it is part of the segment, e.g. .../BTO/BTO:$1)
        if fixed.endswith(("/", "#") if is_url else (":",)):
            segments, rest = _split(fixed), ""
        else:
            segments = _split(fixed)
            rest = segments.pop() if len(segments) > 1 else ""
        node = self._root
        for segment in segments:
            node = node.children.setdefault(segment, _Node())
        compiled = None
        if regex:
            # applied to the variable part as given (anchors like ^...$ are kept)
            try:
                compiled = re.compile(str(regex))
            except re.error:
                compiled = None
        node.patterns.append((rest, suffix, compiled, value, uri))

    def match(self, uri):
        """NamespaceMatch or None."""
        if not uri:
            return None
        key = normalize(uri)
        if not key:
            return None
        exact = self._exact.get(key)
        if exact is not None:
            return NamespaceMatch(exact[0], "exact", exact[1])
        segments = _split(uri)
        sep = "/" if urllib.parse.urlsplit(str(uri).strip()).netloc else ":"
        best = None  # (score, NamespaceMatch)
        node = self._root
        for depth, segment in enumerate(segments):
            node = node.children.get(segment)
            if node is None:
                break
            remaining = segments[depth + 1 :]
            if node.prefix is not None and remaining:
                best = self._better(best, (depth + 1, 0), NamespaceMatch(node.prefix[0], "prefix", node.prefix[1]))
            if node.patterns and remaining:
                rest = sep.join(remaining)
                for rest_prefix, suffix, compiled, value, registered in node.patterns:
                    if not rest.startswith(rest_prefix):
                        continue
                    variable = rest[len(rest_prefix) :]
                    if suffix:
                        # text after '$1' (e.g. '$1.htm'): has to follow the variable part
                        if not variable.endswith(suffix):
                            continue
                        variable = variable[: -len(suffix)]
                    if variable and self._regex_ok(compiled, variable, rest_prefix):
                        best = self._better(
                            best, (depth + 1, len(rest_prefix)), NamespaceMatch(value, "pattern", registered)
                        )
        return best[1] if best else None

    @staticmethod
    def _regex_ok(compiled, variable, rest_prefix):
        """The regex describes the variable part. Registries sometimes include a prefix which
        uri_format already has before '$1' (e.g. 'APO:' in the pattern of
        https://www.yeastgenome.org/observable/APO:$1), so the variable part with it counts too."""
        if compiled is None:
            return True
        return bool(compiled.search(variable) or (rest_prefix and compiled.search(rest_prefix + variable)))

    @staticmethod
    def _better(best, score, match):
        if best is None or score > best[0]:
            return (score, match)
        return best
