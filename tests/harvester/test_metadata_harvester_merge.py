# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT
"""Merging of data links and classification of landing page responses in MetadataHarvester."""

from types import SimpleNamespace

import pytest

from fuji_server.harvester.metadata_harvester import LandingPageState, MetadataHarvester

URL = "https://repo.example.org/data/file.csv"


def test_known_data_link_is_completed_not_duplicated():
    merged = [{"url": URL, "type": "text/csv"}]
    result = MetadataHarvester.merge_content_identifiers(merged, [{"url": URL, "type": None, "size": "2048"}])
    assert result == [{"url": URL, "type": "text/csv", "size": "2048"}]


def test_first_value_wins_for_conflicting_details():
    merged = [{"url": URL, "type": "text/csv"}]
    result = MetadataHarvester.merge_content_identifiers(merged, [{"url": URL, "type": "application/octet-stream"}])
    assert result == [{"url": URL, "type": "text/csv"}]


def test_new_data_link_is_added():
    other = "https://repo.example.org/data/other.nc"
    result = MetadataHarvester.merge_content_identifiers([{"url": URL}], [{"url": other, "type": "application/netcdf"}])
    assert [e["url"] for e in result] == [URL, other]


def test_merged_list_is_not_changed_in_place():
    merged = [{"url": URL}]
    MetadataHarvester.merge_content_identifiers(merged, [{"url": URL, "type": "text/csv"}])
    assert merged == [{"url": URL}]


@pytest.mark.parametrize(
    "status, url, state",
    [
        (200, "https://repo.example.org/ds/1", LandingPageState.ACCESSIBLE),
        (203, "https://repo.example.org/ds/1", LandingPageState.ACCESSIBLE),
        (202, "https://repo.example.org/ds/1", LandingPageState.NOT_DELIVERED),
        (410, "https://repo.example.org/ds/1", LandingPageState.TOMBSTONE),
        (401, "https://repo.example.org/ds/1", LandingPageState.AUTH_REQUIRED),
        (403, "https://repo.example.org/ds/1", LandingPageState.AUTH_REQUIRED),
        (404, "https://repo.example.org/ds/1", LandingPageState.ERROR),
        (500, "https://repo.example.org/ds/1", LandingPageState.ERROR),
        (200, "https://datacite.org/invalid.html", LandingPageState.INVALID_PID),
        (200, None, LandingPageState.ERROR),
        (None, "https://repo.example.org/ds/1", LandingPageState.ERROR),
    ],
)
def test_classify_landing_response(status, url, state):
    harvester = MetadataHarvester("https://repo.example.org/ds/1")
    assert harvester.classify_landing_response(SimpleNamespace(status=status, redirect_url=url)) is state


def test_classify_without_response():
    assert MetadataHarvester("https://repo.example.org/ds/1").classify_landing_response(None) is LandingPageState.ERROR


def test_standard_evidence_without_collector_evidence():
    # collectors which do not distinguish: schema and namespaces determine the document
    assert MetadataHarvester.standard_evidence_of("http://datacite.org/schema", ["http://datacite.org/schema"]) == [
        {"uri": "http://datacite.org/schema", "level": "root"}
    ]


def test_standard_evidence_of_collector():
    # the collector's evidence is taken as given, the schema argument is not added (often only a default)
    evidence = [("http://www.w3.org/ns/dcat#", "root"), ("http://purl.org/dc/terms/", "secondary")]
    assert MetadataHarvester.standard_evidence_of("http://www.schema.org", [], evidence) == [
        {"uri": "http://www.w3.org/ns/dcat#", "level": "root"},
        {"uri": "http://purl.org/dc/terms/", "level": "secondary"},
    ]


@pytest.mark.parametrize(
    "link, expected",
    [
        ({"url": "x", "profile": "https://w3id.org/ro/crate/1.1"}, ["https://w3id.org/ro/crate/1.1"]),
        ({"url": "x", "profile": "a b"}, ["a", "b"]),
        ({"url": "x", "profile": None}, []),
        ({"url": "x"}, []),
    ],
)
def test_link_profiles(link, expected):
    assert MetadataHarvester.link_profiles(link) == expected


@pytest.mark.parametrize(
    "value, key",
    [
        ("Creative Commons Attribution 4.0 International", "CC-BY-4.0"),
        ("Creative Commons Attribution 4.0 International (CC-BY-4.0)", "CC-BY-4.0"),
        ("CC BY 4.0", "CC-BY-4.0"),
        ("cc-by-nc-sa 3.0", "CC-BY-NC-SA-3.0"),
        ("CC0", "CC0"),
        ("MIT License", "MIT"),
        ("https://creativecommons.org/licenses/by/4.0/", "CC-BY-4.0"),
        ("https://creativecommons.org/publicdomain/zero/1.0/", "CC0-1.0"),
        # not clearly a licence
        ("Open Access", None),
        ("Restricted Access", None),
        ("Creative Commons", None),
        ("GPL", None),
        ("All rights reserved", None),
    ],
)
def test_license_key(value, key):
    assert MetadataHarvester.license_key(value) == key


def test_classify_rights_moves_licence_text():
    # DataCite XML: rights text and rightsURI end up in both fields
    metadict = {
        "license": ["Creative Commons Attribution 4.0 International", "https://creativecommons.org/licenses/by/4.0/"],
        "access_level": [
            "Creative Commons Attribution 4.0 International",
            "https://creativecommons.org/licenses/by/4.0/",
            "Open Access",
            "info:eu-repo/semantics/openAccess",
        ],
    }
    MetadataHarvester.classify_rights(metadict)
    assert metadict["access_level"] == ["Open Access", "info:eu-repo/semantics/openAccess"]
    assert metadict["license"] == [
        "Creative Commons Attribution 4.0 International",
        "https://creativecommons.org/licenses/by/4.0/",
    ]


def test_classify_rights_licence_text_not_added_next_to_its_url():
    metadict = {
        "license": ["https://creativecommons.org/licenses/by/4.0/"],
        "access_level": ["CC BY 4.0", "Open Access"],
    }
    MetadataHarvester.classify_rights(metadict)
    assert metadict["license"] == ["https://creativecommons.org/licenses/by/4.0/"]
    assert metadict["access_level"] == ["Open Access"]


def test_classify_rights_licence_text_only_in_access_level():
    metadict = {"access_level": ["CC0 1.0", "public"]}
    MetadataHarvester.classify_rights(metadict)
    assert metadict["license"] == ["CC0 1.0"]
    assert metadict["access_level"] == ["public"]
