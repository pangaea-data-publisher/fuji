# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Does F-UJI read the metadata CORRECTLY?

For every record and every field contained in the source document
(``expectations.RECORDS[...]["fields"]``) there is one test case, e.g.
``test_field[cn-ddi-publication_date]``. The test result therefore shows directly which field
is read incorrectly for which way of offering metadata.

Failure messages:

* ``NOT EXTRACTED``  - the field is in the source document, but missing in F-UJI's
                       ``metadata_merged``
* ``EMPTY VALUES``   - F-UJI returned ``None`` / empty strings next to or instead of values
* ``WRONG VALUE``    - F-UJI returned something different from the source document

The comparison tolerates pure representation differences
("Doe, Jane" == "Jane Doe", "eng" == "en", "2024/01/03" == "2024-01-03",
"https://schema.org/Dataset" == "Dataset") but is strict about content:
missing, wrong, additional or empty values fail.

Expected values given as a ``tuple`` are alternatives: any of them counts as correct (used where
a standard allows two equally valid readings, e.g. a rights statement node or its description).

Further fields (mainly for the records derived from GitHub issues, see ``issue_records.py``):

* ``related_resources``       - {target: relation_type or None}: every target must be found,
                                with that relation type (case-insensitive, without namespace);
                                ``ANY_TARGET`` ("*") as target: some related resource with that
                                relation type (a blank node, whose id changes in every run)
* ``object_content_details``  - {data URL: {"type": mime, "size": number}}: checks type and
                                size of the data links in ``object_content_identifier``
* ``object_format``           - set of MIME types (compared as given; F-UJI normalises IANA URLs only)
* ``object_size``             - number (digits are compared, units ignored)
* ``measured_variable``       - set of variable names
* ``coverage_spatial``        - {"coordinates": (west, south, east, north), "name": place}; exact order
* ``coverage_temporal``       - {"start": date, "end": date}; both in the same entry
"""

import re

import pytest

from fuji_server.harvester.metadata_harvester import MetadataHarvester

from .records import ANY_TARGET, DATE, FOREIGN_VALUES, RECORDS, resolve

# expectation keys that check a part of another merged field
MERGED_KEY = {"object_content_details": "object_content_identifier"}

FIELD_CASES = [
    (record, field) for record, spec in RECORDS.items() if spec.get("fields") is not None for field in spec["fields"]
]


# ----------------------------------------------------------------- normalisation
def _as_list(value) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _name(value):
    if isinstance(value, dict):
        return value.get("name")
    return value


def _person(value) -> str | None:
    value = _name(value)
    if value is None:
        return None
    value = str(value).strip()
    if "," in value:  # "Doe, Jane" -> "Jane Doe"
        family, given = (p.strip() for p in value.split(",", 1))
        value = f"{given} {family}"
    return " ".join(value.lower().split())


def _last_segment(value) -> str:
    return re.split(r"[/#]", str(value).rstrip("/"))[-1].lower()


def _mime(value) -> str:
    """'text/csv; charset=utf-8' -> 'text/csv'. Only IANA media type URLs are normalised by F-UJI
    ('https://www.iana.org/assignments/media-types/text/csv' -> 'text/csv'); URLs of other registries
    (e.g. mime-type.com) are kept as they are, so they are compared verbatim here."""
    return str(value).strip().split(";", 1)[0].strip().lower()


def _flatten_values(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from _flatten_values(v)
    elif isinstance(value, (list, tuple, set)):
        for v in value:
            yield from _flatten_values(v)
    elif value is not None:
        yield value


def _relation(value) -> str:
    return re.split(r"[/#:]", str(value).rstrip("/"))[-1].lower() if value else ""


def check_special(field: str, expected, values: list) -> str | None:
    """Fields whose values are structured (dicts) or need their own comparison."""
    if field == "related_resources":
        found = {}
        for v in values:
            if isinstance(v, dict) and str(v.get("related_resource") or "").strip() not in ("", "None"):
                found.setdefault(str(v.get("related_resource")), set()).add(_relation(v.get("relation_type")))
        problems = []
        for target, rel in expected.items():
            if target == ANY_TARGET:
                if not any(_relation(rel) in rels for rels in found.values()):
                    problems.append(f"no related resource with relation {rel!r}")
                continue
            if target not in found:
                problems.append(f"{target} not found")
            elif rel and _relation(rel) not in found[target]:
                problems.append(f"{target}: relation {rel!r} expected, got {sorted(found[target])}")
        return None if not problems else f"WRONG VALUE: {problems}; F-UJI returned {values!r}"
    if field == "object_content_details":
        by_url = {v.get("url"): v for v in values if isinstance(v, dict)}
        problems = []
        for url, props in expected.items():
            got = by_url.get(url)
            if got is None:
                problems.append(f"{url} not found")
                continue
            if "type" in props and _mime(got.get("type") or "") != _mime(props["type"]):
                problems.append(f"{url}: type {props['type']!r} expected, got {got.get('type')!r}")
            if "size" in props and str(props["size"]) not in re.sub(r"[^\d]", "", str(got.get("size"))):
                problems.append(f"{url}: size {props['size']!r} expected, got {got.get('size')!r}")
        return None if not problems else f"WRONG VALUE: {problems}; F-UJI returned {values!r}"
    if field == "object_format":
        got = {_mime(v) for v in _flatten_values(values)}
        missing = {_mime(e) for e in expected} - got
        return None if not missing else f"WRONG VALUE: formats {sorted(missing)} not found in {values!r}"
    if field == "object_size":
        ok = any(str(expected) == re.sub(r"[^\d]", "", str(v)) for v in _flatten_values(values))
        return None if ok else f"WRONG VALUE: expected size {expected!r}, F-UJI returned {values!r}"
    if field == "measured_variable":
        got = {_name(v) for v in values}
        return None if set(expected) <= got else f"WRONG VALUE: expected {sorted(expected)}, got {values!r}"
    if field == "coverage_spatial":
        # harmonised format: {"name": ..., "coordinates": [west, south, east, north] or [lon, lat]} (floats)
        entries = [v for v in values if isinstance(v, dict)]
        problems = []
        if "coordinates" in expected:
            want = [round(float(c), 4) for c in expected["coordinates"]]
            got = [[round(float(c), 4) for c in e.get("coordinates") or []] for e in entries]
            if want not in got:
                problems.append(f"coordinates {want} (west, south, east, north) not found")
        if "name" in expected and expected["name"] not in {str(e.get("name")).strip() for e in entries}:
            problems.append(f"place name {expected['name']!r} not found")
        return None if not problems else f"WRONG VALUE: {problems}; F-UJI returned {values!r}"
    if field == "coverage_temporal":
        # harmonised format: {"start": ..., "end": ..., "name": ...}, dates compared by their date part
        def _day(value):
            return re.sub(r"\D", "", str(value))[:8] if value else None

        want = (_day(expected.get("start")), _day(expected.get("end")))
        got = [(_day(v.get("start")), _day(v.get("end"))) for v in values if isinstance(v, dict)]
        return None if want in got else f"WRONG VALUE: period {expected!r} not found in {values!r}"
    return "NO RULE"


def _empty(values) -> list:
    return [v for v in values if v is None or str(v).strip() in ("", "None")]


# ----------------------------------------------------------------- per-field checks
def check_field(field: str, expected, actual_raw) -> str | None:
    """None if correct, otherwise a description of the problem."""
    values = _as_list(actual_raw)
    if not values:
        return f"NOT EXTRACTED: F-UJI returned no value for '{field}' (expected {expected!r})"
    special = check_special(field, expected, values)
    if special != "NO RULE":
        return special
    if field == "object_content_identifier":
        values = [v.get("url") if isinstance(v, dict) else v for v in values]
    if field == "publisher":
        values = [_name(v) for v in values]
    if empty := _empty(values):
        return f"EMPTY VALUES: {empty!r} in {values!r}"

    if field in ("title", "summary"):
        ok = {str(v).strip() for v in values} == {expected}
    elif field == "creator":
        ok = {_person(v) for v in values} == {_person(e) for e in expected}
    elif field in ("publisher", "keywords", "object_content_identifier"):
        ok = set(values) == expected
    elif field == "publication_date":
        full = re.sub(r"\D", "", DATE)
        # compare the date part only ("2024-01-03T00:00:00" -> "20240103")
        digits = [re.sub(r"\D", "", str(v))[:8] for v in values]
        required = re.sub(r"\D", "", expected)
        ok = all(len(d) >= 4 and full.startswith(d) for d in digits) and any(d.startswith(required) for d in digits)
    elif field == "language":
        ok = all(_last_segment(v) in {"en", "eng", "english"} for v in values)
    elif field == "object_type":
        ok = _last_segment(expected) in {_last_segment(v) for v in values}
    elif field in ("license", "access_level", "object_identifier"):
        ok = any(e in values for e in expected) if isinstance(expected, tuple) else expected in values
    elif field == "access_free":
        ok = all(str(v).lower() == "true" for v in values)
    else:  # pragma: no cover
        raise AssertionError(f"No check rule for field {field}")
    return None if ok else f"WRONG VALUE: expected {expected!r}, F-UJI returned {values!r}"


@pytest.mark.parametrize(("record", "field"), FIELD_CASES, ids=[f"{r}-{f}" for r, f in FIELD_CASES])
def test_field(harvested, fuji_test_server, record, field):
    r = harvested(record)
    expected = resolve(RECORDS[record]["fields"][field], r.url, fuji_test_server.base_url)
    problem = check_field(field, expected, r.merged.get(MERGED_KEY.get(field, field)))
    if problem:
        pytest.fail(f"{record} / {field}: {problem}\n\n{r.summary()}", pytrace=False)


@pytest.mark.parametrize("record", [k for k, v in RECORDS.items() if v.get("fields")])
def test_no_values_from_other_nodes(harvested, record):
    """Titles/licences/names of catalogues, sub-datasets, web pages or neighbouring datasets
    must not end up in the dataset's metadata."""
    r = harvested(record)
    leaked = sorted(FOREIGN_VALUES & set(_flatten(r.merged)))
    if leaked:
        pytest.fail(f"{record}: values of other nodes taken over: {leaked}\n\n{r.summary()}", pytrace=False)


@pytest.mark.parametrize("record", [k for k, v in RECORDS.items() if not v.get("fields") and v["fields"] is not None])
def test_nothing_found_where_nothing_offered(harvested, record):
    r = harvested(record)
    if r.field("title"):
        pytest.fail(f"{record}: page offers no metadata, but F-UJI found some\n\n{r.summary()}", pytrace=False)


def _flatten(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from _flatten(v)
    elif isinstance(value, (list, tuple, set)):
        for v in value:
            yield from _flatten(v)
    elif value is not None:
        yield str(value)


@pytest.mark.parametrize("record", list(RECORDS))
def test_no_licence_in_access_level(harvested, record):
    """Licences (URLs and rights texts which clearly name a licence) belong in 'license', not in 'access_level'
    (DataCite and others fill both from the same rights elements)."""
    r = harvested(record)
    licences = [
        v
        for v in r.field("access_level")
        if MetadataHarvester.is_license_value(v) or MetadataHarvester.is_license_text(v)
    ]
    if licences:
        pytest.fail(f"{record}: licence(s) in access_level: {licences}\n{r.summary()}", pytrace=False)
