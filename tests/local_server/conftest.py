# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Fixtures for F-UJI tests against locally served, self-defined test pages.

The server runs once per test session on a free port (or ``FUJI_TEST_PORT``).
Preprocessor initialisation is done by the session-wide autouse fixture
``preprocessor`` in ``tests/conftest.py``.

Each record is harvested by F-UJI exactly once per session (``harvested``); all
recognition and field tests read from that result. The tests are synchronous,
pytest-asyncio is not required.
"""

from __future__ import annotations

import asyncio
import json
import os
import traceback
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from fuji_server.controllers.fair_check import FAIRCheck

from .server import FujiTestServer, LoggedRequest

HERE = Path(__file__).parent
CONTEXT_DIR = HERE / "contexts"
# remote JSON-LD contexts that are served offline from tests/local_server/contexts/
OFFLINE_JSONLD_CONTEXTS = {
    "schema.org": CONTEXT_DIR / "schemaorg-context.jsonld",
    # official RO-Crate 1.1 context (ResearchObject/ro-crate, docs/_specification/1.1/context.jsonld)
    "w3id.org/ro/crate/1.1/context": CONTEXT_DIR / "rocrate-1.1-context.jsonld",
}


@pytest.fixture(scope="session", autouse=True)
def offline_jsonld_contexts():
    """With ``"@context": "https://schema.org/"`` RDFLib fetches the context from the web.

    To keep the tests stable and offline, this fetch is redirected to a local copy.
    Set ``FUJI_TEST_LIVE_CONTEXTS=1`` to use the real context.
    """
    if os.environ.get("FUJI_TEST_LIVE_CONTEXTS") == "1":
        yield
        return
    from rdflib.plugins.shared.jsonld import context as rdflib_context

    original = rdflib_context.source_to_json

    def patched(source, *args, **kwargs):
        if isinstance(source, str):
            location = source.split("://", 1)[-1].lower().removeprefix("www.")
            for name, path in OFFLINE_JSONLD_CONTEXTS.items():
                # "schema.org" matches the whole host, longer keys match the URL path
                if location.split("/", 1)[0] == name or ("/" in name and location.startswith(name)):
                    return json.loads(path.read_text(encoding="utf-8")), None
        return original(source, *args, **kwargs)

    rdflib_context.source_to_json = patched
    yield
    rdflib_context.source_to_json = original


@pytest.fixture(scope="session")
def fuji_test_server():
    port = int(os.environ.get("FUJI_TEST_PORT", "0"))
    with FujiTestServer(port=port) as server:
        yield server


@dataclass
class HarvestResult:
    """Compact view of what F-UJI found for a record."""

    record: str
    url: str
    check: FAIRCheck
    requests: list[LoggedRequest]
    error: str | None = None
    # all requests to the test server during the harvest, also those to other records
    # (e.g. a PID record redirecting to the landing page of another record)
    all_requests: list[LoggedRequest] = field(default_factory=list)

    @property
    def unmerged(self) -> list[dict]:
        return self.check.metadata_unmerged

    @property
    def merged(self) -> dict:
        return self.check.metadata_merged

    @property
    def source_names(self) -> set[str]:
        """Names of the MetadataSources, e.g. {'XML_NEGOTIATED', 'SCHEMAORG_EMBEDDED'}."""
        return {name for name, _method in self.check.metadata_harvester.metadata_sources}

    @property
    def offered(self) -> set[tuple[str, str]]:
        """(offering_method, format) of all entries in metadata_unmerged."""
        return {(str(m.get("offering_method")), str(m.get("format"))) for m in self.unmerged}

    @property
    def namespaces(self) -> set[str]:
        """All namespaces F-UJI recorded (per harvested document and linked namespaces), without
        trailing '#' or '/'."""
        found = set()
        for m in self.unmerged:
            ns = m.get("namespaces") or []
            found.update(ns if isinstance(ns, list) else [ns])
        harvester = self.check.metadata_harvester
        found.update(getattr(harvester, "namespace_uri", []) or [])
        found.update((getattr(harvester, "linked_namespace_uri", {}) or {}).keys())
        return {str(n).rstrip("#/") for n in found if n}

    def field(self, key: str) -> list:
        """Field from the merged metadata, always as a list."""
        value = self.merged.get(key)
        if value is None:
            return []
        return value if isinstance(value, list) else [value]

    def summary(self) -> str:
        lines = [f"Record {self.record} ({self.url})", f"  sources: {sorted(self.source_names)}"]
        for m in self.unmerged:
            lines.append(f"  - {m.get('offering_method')!s:22} {m.get('format')!s:10} {str(m.get('schema'))[:70]}")
        lines.append("  merged:")
        for k in sorted(self.merged):
            lines.append(f"    {k}: {self.merged[k]!r}"[:200])
        lines.append("  requests:")
        for r in self.requests:
            lines.append(f"    {r.method} {r.path} [{r.accept}] -> {r.status} {r.served_file} ({r.content_type})")
        return "\n".join(lines)


def run_harvest(server: FujiTestServer, record: str, **fair_check_kwargs) -> HarvestResult:
    url = server.url(record)
    server.clear_log()
    kwargs = {
        "test_debug": True,
        "use_datacite": False,  # no requests to api.datacite.org
        "use_github": False,
        "use_headless_browser": False,
    }
    kwargs.update(fair_check_kwargs)
    ft = FAIRCheck(uid=url, **kwargs)
    error = None
    try:
        # like the API controller: one request context (content cache, request memo, route log) per assessment
        with ft.request_context():
            asyncio.run(ft.harvest_all_metadata())
            ft.set_harvested_metadata()
    except Exception as e:
        error = "".join(traceback.format_exception_only(type(e), e)).strip()
        tb = traceback.extract_tb(e.__traceback__)[-1]
        error += f" (in {Path(tb.filename).name}:{tb.lineno} {tb.name})"
    return HarvestResult(record, url, ft, server.requests_for(record), error, list(server.request_log))


@pytest.fixture(scope="session")
def harvested(fuji_test_server):
    """``harvested("cn-datacite")`` -> HarvestResult, computed once per session and record."""
    cache: dict[str, HarvestResult] = {}

    def _get(record: str) -> HarvestResult:
        if record not in cache:
            cache[record] = run_harvest(fuji_test_server, record)
        result = cache[record]
        if result.error:
            pytest.fail(f"{record}: F-UJI CRASHED while harvesting: {result.error}", pytrace=False)
        return result

    return _get
