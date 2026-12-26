# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Does F-UJI recognise HOW the metadata is offered?

Per record (see ``expectations.RECORDS``):

* ``test_sources``      - the right MetadataSources (e.g. XML_SIGNPOSTING_LINKS)
* ``test_offering``     - right offering method and format in metadata_unmerged
                          (e.g. ('signposting', 'xml')), nothing misclassified
* ``test_schema``       - the right metadata schema / namespace is identified
* ``test_landing_page`` - starting from a PID, the right landing page is found
* ``test_landing_page_state`` - the response to the landing page URL is classified correctly
* ``test_namespaces``   - namespaces used in the metadata (e.g. PROV) are recognised
* ``test_standards``    - the metadata standard is identified as F-UJI's community standards metric
                          (FsF-R1.3-01M) does it: from the namespaces, looked up in metadata_standards.yaml

Records without ``sources`` / ``offered`` (some issue records, where F-UJI's classification
is not the point of the test) are not checked by ``test_sources`` / ``test_offering``.
"""

import collections

import pytest

from fuji_server.evaluators.fair_evaluator_community_metadata import FAIREvaluatorCommunityMetadata
from fuji_server.helper.preprocessor import Preprocessor

from .records import NOT_STANDARDS, RECORDS, SCHEMAS, SECONDARY_STANDARDS, STANDARDS, resolve


def _matches(expected, actual: str) -> bool:
    return actual in expected if isinstance(expected, frozenset) else actual == expected


def _pair_matches(exp_pair, act_pair) -> bool:
    return _matches(exp_pair[0], act_pair[0]) and _matches(exp_pair[1], act_pair[1])


def _fmt(pair) -> str:
    return "(" + ", ".join("|".join(sorted(p)) if isinstance(p, frozenset) else p for p in pair) + ")"


@pytest.mark.parametrize("record", [k for k, v in RECORDS.items() if "sources" in v])
def test_sources(harvested, record):
    r = harvested(record)
    expected = RECORDS[record]["sources"]
    if r.source_names != expected:
        pytest.fail(
            f"{record}: expected sources {sorted(expected)}, F-UJI found {sorted(r.source_names)}\n\n{r.summary()}",
            pytrace=False,
        )


@pytest.mark.parametrize("record", [k for k, v in RECORDS.items() if "offered" in v])
def test_offering(harvested, record):
    r = harvested(record)
    expected = RECORDS[record]["offered"]
    missing = [_fmt(e) for e in expected if not any(_pair_matches(e, a) for a in r.offered)]
    unexpected = sorted(a for a in r.offered if not any(_pair_matches(e, a) for e in expected))
    if missing or unexpected:
        pytest.fail(
            f"{record}: not recognised: {missing}; misclassified as: {unexpected}\n\n{r.summary()}", pytrace=False
        )


@pytest.mark.parametrize("record", list(SCHEMAS))
def test_schema(harvested, record):
    r = harvested(record)
    expected = SCHEMAS[record]
    options = expected if isinstance(expected, frozenset) else {expected}
    reported = [str(m.get("schema")) for m in r.unmerged] + [
        str(n) for m in r.unmerged for n in m.get("namespaces") or []
    ]
    if not any(opt in rep for opt in options for rep in reported):
        pytest.fail(
            f"{record}: expected schema {sorted(options)}, F-UJI reported {[str(m.get('schema')) for m in r.unmerged]}",
            pytrace=False,
        )


@pytest.mark.parametrize("record", [k for k, v in RECORDS.items() if "landing" in v])
def test_landing_page(harvested, fuji_test_server, record):
    r = harvested(record)
    expected = resolve(RECORDS[record]["landing"], fuji_test_server.url(record), fuji_test_server.base_url)
    if r.check.landing_url != expected:
        pytest.fail(f"{record}: expected landing page {expected}, F-UJI used {r.check.landing_url}", pytrace=False)


@pytest.mark.parametrize("record", [k for k, v in RECORDS.items() if "landing_state" in v])
def test_landing_page_state(harvested, record):
    """How the response to the landing page URL is classified (200 accessible, 410 tombstone, 403 ...)."""
    r = harvested(record)
    state = getattr(r.check.landing_page_state, "value", None)
    accessible = r.check.isLandingPageAccessible
    expected = (RECORDS[record]["landing_state"], RECORDS[record]["landing_accessible"])
    if (state, accessible) != expected:
        pytest.fail(
            f"{record}: expected landing page state/accessible {expected}, F-UJI: {(state, accessible)}",
            pytrace=False,
        )


@pytest.mark.parametrize("record", [k for k, v in RECORDS.items() if "namespaces" in v])
def test_namespaces(harvested, record):
    r = harvested(record)
    missing = sorted(n for n in RECORDS[record]["namespaces"] if n.rstrip("#/") not in r.namespaces)
    if missing:
        pytest.fail(
            f"{record}: namespaces not recognised: {missing}; F-UJI recorded {sorted(r.namespaces)}", pytrace=False
        )


@pytest.mark.parametrize("record", sorted(set(STANDARDS) | set(NOT_STANDARDS)))
def test_standards(harvested, record):
    r = harvested(record)
    evaluator = FAIREvaluatorCommunityMetadata(r.check)
    evaluator.retrieve_metadata_standards_from_namespaces()  # namespaces only, no repository APIs
    found = {s.get("name") for s in evaluator.found_metadata_standards}
    problems = []
    for expected in STANDARDS.get(record, ()):
        options = expected if isinstance(expected, tuple) else (expected,)
        if not found & set(options):
            problems.append(f"{' or '.join(options)} not identified")
    wrong = found & NOT_STANDARDS.get(record, set())
    if wrong:
        problems.append(f"wrongly identified: {sorted(wrong)}")
    if problems:
        pytest.fail(
            f"{record}: {'; '.join(problems)}; F-UJI identified {sorted(found)} "
            f"from the namespaces {sorted(set(r.check.namespace_uri))}",
            pytrace=False,
        )


@pytest.mark.parametrize("record", sorted(SECONDARY_STANDARDS))
def test_standards_with_secondary_evidence(harvested, record, monkeypatch):
    """With metadata_standards_secondary_evidence = true, namespaces only used within a document count too."""
    monkeypatch.setattr(Preprocessor, "metadata_standards_secondary_evidence", True)
    r = harvested(record)
    evaluator = FAIREvaluatorCommunityMetadata(r.check)
    evaluator.retrieve_metadata_standards_from_namespaces()
    found = {s.get("name") for s in evaluator.found_metadata_standards}
    missing = SECONDARY_STANDARDS[record] - found
    if missing:
        pytest.fail(
            f"{record}: {sorted(missing)} not identified with secondary evidence; found {sorted(found)}", pytrace=False
        )


@pytest.mark.parametrize("record", list(RECORDS))
def test_no_repeated_requests(harvested, record):
    """Every URL is requested at most once per Accept header (request memo): content negotiation
    on a PID which redirects to the landing page must not request the landing page again.
    (The retry with a browser-like User-Agent after a 403 is a different request.)"""
    r = harvested(record)
    counts = collections.Counter((q.path, q.accept, q.user_agent) for q in r.all_requests)
    repeated = sorted(f"{path} [{accept}] x{n}" for (path, accept, _ua), n in counts.items() if n > 1)
    if repeated:
        pytest.fail(f"{record}: requested more than once: {repeated}\n{r.summary()}", pytrace=False)
