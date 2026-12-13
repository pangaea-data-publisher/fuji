# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import pytest

from fuji_server.helper.linked_vocab_helper import LinkedVocabHelper


def test_linked_vocab_helper():
    linked_vocab_helper_ = LinkedVocabHelper()
    assert not linked_vocab_helper_.linked_vocab_dict
    linked_vocab_helper_.set_linked_vocab_dict()
    assert linked_vocab_helper_.linked_vocab_dict
    # test entries from two different files are present
    assert "bioportal.aba-amb" in linked_vocab_helper_.linked_vocab_dict
    assert "bioregistry.3dmet" in linked_vocab_helper_.linked_vocab_dict


@pytest.fixture(scope="module")
def lov_helper():
    builder = LinkedVocabHelper({})
    builder.set_linked_vocab_index()
    return LinkedVocabHelper(builder.linked_vocab_index)


@pytest.mark.parametrize(
    "iri, namespace",
    [
        ("http://www.w3.org/ns/dcat#Dataset", "http://www.w3.org/ns/dcat#"),
        ("http://purl.org/dc/terms/title", "http://purl.org/dc/terms/"),
        ("http://vocab.nerc.ac.uk/collection/P01/current/PSALST01/", "http://vocab.nerc.ac.uk/collection/P01/current/"),
        # the registry pattern includes the prefix which uri_format has before $1 (^BTO:\d{7}$)
        ("http://purl.bioontology.org/ontology/BTO/BTO:0000146", "http://purl.bioontology.org/ontology/BTO/BTO:"),
        # text after $1 in uri_format ($1.htm)
        ("https://sitem.herts.ac.uk/aeru/bpdb/Reports/2404.htm", "https://sitem.herts.ac.uk/aeru/bpdb/Reports/"),
        # the longest namespace wins (formerly the last matching entry)
        ("https://data.4dnucleome.org/biosources/4DNSR73BT2A2", "https://data.4dnucleome.org/biosources/"),
        # '[' in uri_format (formerly used as regex: crash)
        (
            "http://www.cabri.org/CABRI/srs-bin/wgetz?-e+-page+EntryPage+[dsmz_mutz-id:ACC 291]",
            "http://www.cabri.org/CABRI/srs-bin/wgetz?-e+-page+EntryPage+[",
        ),
    ],
)
def test_term_iri(lov_helper, iri, namespace):
    entry = lov_helper.get_linked_vocab_by_iri(iri)
    assert entry is not None, iri
    assert entry["namespace"] == namespace


@pytest.mark.parametrize(
    "iri",
    [
        "https://sitem.herts.ac.uk/aeru/bpdb/Reports/2404",  # suffix .htm missing
        "https://orcid.org/0000-0002-1825-0097",  # identifier registries are ignored
        "",
        None,
    ],
)
def test_term_iri_unknown(lov_helper, iri):
    assert lov_helper.get_linked_vocab_by_iri(iri) is None


@pytest.mark.parametrize(
    "iri, namespace",
    [
        ("http://purl.org/dc/terms", "http://purl.org/dc/terms/"),
        ("http://purl.org/dc/terms/", "http://purl.org/dc/terms/"),
        ("http://www.w3.org/ns/dcat", "http://www.w3.org/ns/dcat#"),
        ("http://www.w3.org/2001/XMLSchema", "http://www.w3.org/2001/XMLSchema#"),
        # namespace ending with ':' (looked up without it)
        ("http://identifiers.org/mp/MP:", "http://identifiers.org/mp/MP:"),
    ],
)
def test_namespace_iri(lov_helper, iri, namespace):
    entry = lov_helper.get_linked_vocab_by_iri(iri, isnamespaceIRI=True)
    assert entry is not None, iri
    assert entry["namespace"] == namespace


@pytest.mark.parametrize(
    "iri",
    [
        # formerly found as substring of http://www.w3.org/2001/XMLSchema#
        "http://www.w3.org/2001/XMLSchema-instance",
        "http://purl.org/dc/termsX",
    ],
)
def test_namespace_iri_unknown(lov_helper, iri):
    assert lov_helper.get_linked_vocab_by_iri(iri, isnamespaceIRI=True) is None


def test_every_registered_namespace_is_found(lov_helper):
    # formerly 431 of the registered namespaces were not found as namespace
    missing = []
    for subdomains in lov_helper.linked_vocab_index.values():
        for entries in subdomains.values():
            for entry in entries:
                if not lov_helper.get_linked_vocab_by_iri(entry["namespace"], isnamespaceIRI=True):
                    missing.append(entry["namespace"])
    assert not missing, missing[:20]


def test_index_filled_after_first_lookup():
    index = {}
    helper = LinkedVocabHelper(index)
    assert helper.get_linked_vocab_by_iri("http://purl.org/dc/terms/title") is None
    builder = LinkedVocabHelper(index)
    builder.set_linked_vocab_index()  # fills the same dict
    assert helper.get_linked_vocab_by_iri("http://purl.org/dc/terms/title") is not None
