# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

# fuji_server/helper/mime_helper.py
import threading

from s_uji import FileMatcher

FILE_MATCHER = FileMatcher.cached()  # loaded once, when this module is imported
_lock = threading.Lock()  # FileMatcher is not thread-safe


def identify_mime(data, filename=None):
    with _lock:
        rec = FILE_MATCHER.identify(data[:65536], filename)
    ids = rec.get("identifiers") or []
    return ids[0]["value"] if ids else None
