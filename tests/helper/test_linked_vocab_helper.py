# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import pytest

from fuji_server.helper.linked_vocab_helper import LinkedVocabHelper


def test_load_registries():
    registries = LinkedVocabHelper.load_registries()
    # test entries from two different files are present
    assert "bioportal.aba-amb" in registries
    assert "bioregistry.3dmet" in registries


@pytest.fixture(scope="module")
def lov_helper():
    return LinkedVocabHelper()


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
    missing = [
        namespace
        for namespace in lov_helper.linked_vocab_index.namespaces
        if not lov_helper.get_linked_vocab_by_iri(namespace, isnamespaceIRI=True)
    ]
    assert not missing, missing[:20]


def test_default_index_is_built_once(lov_helper):
    assert len(lov_helper.linked_vocab_index) > 0
    assert LinkedVocabHelper().linked_vocab_index is lov_helper.linked_vocab_index
    entry = lov_helper.get_linked_vocab_by_iri("http://purl.org/dc/terms/title")
    assert entry["namespace"] == "http://purl.org/dc/terms/"


@pytest.mark.parametrize("iri", ["http://[example.org/x", "https://example.org]/x", "http://[purl.org/dc/terms/]"])
@pytest.mark.parametrize("is_namespace", [True, False])
def test_malformed_iri(lov_helper, iri, is_namespace):
    """Malformed URLs in metadata (urlsplit: ValueError 'Invalid IPv6 URL') belong to no vocabulary."""
    assert lov_helper.get_linked_vocab_by_iri(iri, isnamespaceIRI=is_namespace) is None


@pytest.mark.parametrize("version", ["1.1", "2.1"])
@pytest.mark.parametrize("term", ["quantity#Length", "unit#Meter", "unit/M"])
def test_qudt_versions(lov_helper, version, term):
    """Terms of older QUDT versions, e.g. used by PANGAEA for the measured variables."""
    iri = f"http://qudt.org/{version}/vocab/{term}"
    namespace = iri.replace("#", "/").rsplit("/", 1)[0]
    assert lov_helper.get_linked_vocab_by_iri(iri, vocabularies_only=True)["prefix"] == "qudt"
    assert lov_helper.get_linked_vocab_by_iri(namespace, isnamespaceIRI=True, vocabularies_only=True)


@pytest.mark.parametrize("host", ["https://gcmd.earthdata.nasa.gov", "http://gcmdservices.gsfc.nasa.gov"])
def test_gcmd(lov_helper, host):
    iri = host + "/kms/concept/8e770fe1-6e82-43aa-9f8a-75d217d7e6cb"
    assert lov_helper.get_linked_vocab_by_iri(iri, vocabularies_only=True)["prefix"] == "gcmd"
    assert lov_helper.get_linked_vocab_by_iri(host + "/kms/concept", isnamespaceIRI=True, vocabularies_only=True)


@pytest.mark.parametrize("term", ["access_right/c_f1cf", "resource_type/c_5ce6", "version/c_970fb48d4fbd8a85"])
def test_coar(lov_helper, term):
    iri = "http://purl.org/coar/" + term
    assert lov_helper.get_linked_vocab_by_iri(iri, vocabularies_only=True)["prefix"].startswith("coar.")
    assert lov_helper.get_linked_vocab_by_iri(iri.rsplit("/", 1)[0], isnamespaceIRI=True, vocabularies_only=True)


@pytest.mark.parametrize(
    "iri, namespace",
    [
        (
            "http://def.isotc211.org/iso19115/-1/2018/CitationInformation#CI_RoleCode",
            "http://def.isotc211.org/iso19115",
        ),
        ("http://def.isotc211.org/iso19107/2003/GeometricPrimitive#GM_Point", "http://def.isotc211.org/iso19107"),
        ("http://def.isotc211.org/19108/2002/TemporalObjects#TM_Instant", "http://def.isotc211.org/19108"),
    ],
)
def test_iso_terms(lov_helper, iri, namespace):
    """The registry pattern has to match although '#' is compared as '/'."""
    assert lov_helper.get_linked_vocab_by_iri(iri, vocabularies_only=True)["namespace"] == namespace


@pytest.mark.parametrize("iri", ["http://def.isotc211.org/iso191150/x#y", "http://def.isotc211.org/iso19139/2007/x#y"])
def test_iso_terms_not_counted(lov_helper, iri):
    """Another number, and the metadata schema ISO 19139 (non_vocabulary_namespaces.txt)"""
    assert lov_helper.get_linked_vocab_by_iri(iri, vocabularies_only=True) is None


@pytest.mark.parametrize("is_namespace", [True, False])
def test_fhir_code_systems(lov_helper, is_namespace):
    def lookup(name):
        return lov_helper.get_linked_vocab_by_iri("http://hl7.org/fhir/" + name, is_namespace, vocabularies_only=True)

    for name in ("CodeSystem/observation-status", "ValueSet/languages", "sid/icd-10", "sid/icd-10/A00", "sid/cvx"):
        assert lookup(name), name
    # identifiers of persons and the data structures of FHIR are no vocabularies
    for name in ("sid/us-ssn", "sid/us-npi", "StructureDefinition/Patient", "Patient"):
        assert lookup(name) is None, name


def test_fhir_ids():
    registries = LinkedVocabHelper.load_registries()
    assert all(entry["id"] == key for key, entry in registries.items() if key.startswith("fhir."))


@pytest.mark.parametrize("path", ["profiles/TrainingMaterial/1.0-RELEASE", "types/Protein", "terms/taxonomicRange"])
def test_bioschemas(lov_helper, path):
    """Bioschemas extends schema.org: a vocabulary used in addition to the schema, schema.org itself does not count."""
    entry = lov_helper.get_linked_vocab_by_iri("https://bioschemas.org/" + path, vocabularies_only=True)
    # the evaluator looks up the namespace found, without trailing '/'
    assert entry["namespace"] == "https://bioschemas.org/" + path.split("/")[0] + "/"
    namespace = entry["namespace"].rstrip("/")
    assert lov_helper.get_linked_vocab_by_iri(namespace, isnamespaceIRI=True, vocabularies_only=True)
    # given as text: only the IRI without its last segment is known
    parent = "https://bioschemas.org/" + path.rsplit("/", 1)[0]
    assert lov_helper.get_linked_vocab_by_iri(parent, isnamespaceIRI=True, vocabularies_only=True)
    assert lov_helper.get_linked_vocab_by_iri("https://bioschemas.org/community", isnamespaceIRI=True) is None
    assert lov_helper.get_linked_vocab_by_iri("http://schema.org/Protein", vocabularies_only=True) is None
