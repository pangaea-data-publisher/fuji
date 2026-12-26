# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Consistency of fuji_server/data/metadata_standards.yaml as used for the identification of
metadata standards (FsF-R1.3-01M), see MetadataHelper / NamespaceMatcher."""

import collections
from pathlib import Path

import pytest

import fuji_server
import yaml
from fuji_server.helper.metadata_helper import PREFIX_IDENTIFIER_TYPES, build_standards_matcher
from fuji_server.helper.namespace_matcher import NamespaceMatcher, normalize

YAML_PATH = Path(fuji_server.__file__).parent / "data" / "metadata_standards.yaml"


@pytest.fixture(scope="module")
def standards():
    with open(YAML_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


def test_fuji_ids_are_unique(standards):
    owners = collections.defaultdict(list)
    for key, standard in standards.items():
        for identifier in standard.get("identifier") or []:
            value = str(identifier.get("value"))
            if identifier.get("type") == "local" and value.startswith("fuji:"):
                owners[value].append(key)
    duplicates = {fuji_id: keys for fuji_id, keys in owners.items() if len(keys) > 1}
    assert not duplicates, f"fuji ids used by more than one standard: {duplicates}"


def test_namespaces_and_schemas_belong_to_one_standard(standards):
    owners = collections.defaultdict(set)
    for key, standard in standards.items():
        for identifier in standard.get("identifier") or []:
            if identifier.get("type") in PREFIX_IDENTIFIER_TYPES:
                owners[normalize(identifier.get("value"))].add(key)
    duplicates = {uri: sorted(keys) for uri, keys in owners.items() if len(keys) > 1}
    assert not duplicates, f"namespace/schema URIs registered for more than one standard: {duplicates}"


def test_namespaces_and_schemas_are_listed_in_urls(standards):
    # 'urls' is the list of all URIs of a standard (exact match)
    missing = []
    for key, standard in standards.items():
        urls = {normalize(u) for u in standard.get("urls") or []}
        for identifier in standard.get("identifier") or []:
            if identifier.get("type") in PREFIX_IDENTIFIER_TYPES and normalize(identifier.get("value")) not in urls:
                missing.append((key, identifier.get("value")))
    assert not missing, f"namespace/schema URIs missing in 'urls': {missing}"


def test_every_namespace_identifies_its_standard(standards):
    matcher = build_standards_matcher(standards)
    assert isinstance(matcher, NamespaceMatcher)
    wrong = []
    for key, standard in standards.items():
        for identifier in standard.get("identifier") or []:
            if identifier.get("type") in PREFIX_IDENTIFIER_TYPES:
                match = matcher.match(identifier.get("value"))
                if match is None or match.value != key:
                    wrong.append((key, identifier.get("value"), match.value if match else None))
    assert not wrong, f"namespace/schema URIs identifying another (or no) standard: {wrong}"
