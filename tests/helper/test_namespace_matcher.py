# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import pytest

from fuji_server.helper.namespace_matcher import NamespaceMatcher, normalize


@pytest.fixture
def matcher():
    m = NamespaceMatcher()
    m.add("http://www.isotc211.org/2005/gmd", "iso", prefix=True)
    m.add("https://standards.iso.org/iso/19115/-3/mdb/2.0", "iso", prefix=True)
    m.add("http://www.spase-group.org/data/schema", "spase", prefix=True)
    m.add("ddi:instance:3_2", "ddi", prefix=True)
    m.add("http://ddialliance.org/Specification", "ddi-other", prefix=True)
    m.add("http://ddialliance.org/Specification/DDI-CDI/1.0/XMLSchema/", "ddi-cdi", prefix=True)
    m.add("http://openaire.eu", "openaire", prefix=True)  # bare host
    m.add("http://inspire.ec.europa.eu/", "inspire")  # homepage: exact only
    return m


@pytest.mark.parametrize(
    "uri, expected",
    [
        ("http://www.isotc211.org/2005/gmd/", "isotc211.org/2005/gmd"),
        ("https://isotc211.org/2005/gmd#", "isotc211.org/2005/gmd"),
        ("HTTP://WWW.ISOTC211.ORG/2005/gmd", "isotc211.org/2005/gmd"),
        ("  urn:isbn:1-931666-22-9 ", "urn/isbn/1-931666-22-9"),
        ("eml://ecoinformatics.org/eml-2.1.1", "eml://ecoinformatics.org/eml-2.1.1"),
    ],
)
def test_normalize(uri, expected):
    assert normalize(uri) == expected


@pytest.mark.parametrize(
    "uri, value, rule",
    [
        ("https://isotc211.org/2005/gmd/", "iso", "exact"),
        ("http://www.isotc211.org/2005/gmd/gmd.xsd", "iso", "prefix"),
        ("http://standards.iso.org/iso/19115/-3/mdb/2.0/mdb.xsd", "iso", "prefix"),
        ("https://spase-group.org/data/schema/spase-2_7_0.xsd", "spase", "prefix"),
        ("ddi:instance:3_2", "ddi", "exact"),
        # the longest prefix wins
        ("http://ddialliance.org/Specification/DDI-CDI/1.0/XMLSchema/ddi-cdi.xsd", "ddi-cdi", "prefix"),
        ("http://ddialliance.org/Specification/DDI-Codebook/2.5/", "ddi-other", "prefix"),
        ("http://inspire.ec.europa.eu", "inspire", "exact"),
        ("http://openaire.eu/", "openaire", "exact"),
    ],
)
def test_match(matcher, uri, value, rule):
    match = matcher.match(uri)
    assert match is not None, uri
    assert (match.value, match.rule) == (value, rule)


@pytest.mark.parametrize(
    "uri",
    [
        "http://www.isotc211.org/2005/gmdx",  # prefix only at segment boundaries
        "http://www.isotc211.org/2005",  # above a registered namespace
        "ddi:instance:3_3",
        "ddi:instance",
        "http://inspire.ec.europa.eu/theme/hy",  # homepage: not as prefix
        "http://openaire.eu/vocab/term",  # bare host: not as prefix
        "",
        None,
    ],
)
def test_no_match(matcher, uri):
    assert matcher.match(uri) is None


def test_urn_prefix():
    m = NamespaceMatcher()
    m.add("ddi:instance", "ddi", prefix=True)
    assert m.match("ddi:instance:3_2").rule == "prefix"
    assert m.match("ddi:instances:3_2") is None


def test_pattern_like_uri_format():
    m = NamespaceMatcher()
    m.add("http://identifiers.org/3dmet/$1", "3dmet", regex=r"^B\d{5}$")
    m.add("https://spase-group.org/data/schema/spase-$1", "spase")
    assert m.match("http://identifiers.org/3dmet/B00162").value == "3dmet"
    assert m.match("http://identifiers.org/3dmet/X1") is None  # regex of the variable part
    assert m.match("http://identifiers.org/3dmet") is None  # nothing after the fixed part
    match = m.match("http://www.spase-group.org/data/schema/spase-2.8.0.xsd")
    assert (match.value, match.rule) == ("spase", "pattern")
    assert m.match("http://www.spase-group.org/data/schema/other.xsd") is None


def test_conflicts_are_recorded():
    m = NamespaceMatcher()
    m.add("http://example.org/ns", "a", prefix=True)
    m.add("https://www.example.org/ns/", "b", prefix=True)
    assert m.conflicts == [("example.org/ns", "a", "b")]
    assert m.match("http://example.org/ns/x").value == "a"  # the first registration wins


def test_pattern_details():
    m = NamespaceMatcher()
    m.add("http://www.w3.org/ns/dcat#$1", "dcat")
    m.add("https://www.yeastgenome.org/observable/APO:$1", "apo", regex=r"^APO:\d{7}$")
    m.add("https://sitem.herts.ac.uk/aeru/bpdb/Reports/$1.htm", "bpdb", regex=r"^\d+$")
    m.add("http://www.cbioportal.org/study?id=$1#summary", "cbio")
    m.add("http://rna.rega.kuleuven.be/cgi-bin/rnamods/rnashow.pl?$1", "rna", regex=r"^\d{3}$")
    assert m.match("http://www.w3.org/ns/dcat#Dataset").value == "dcat"  # '#' separates segments
    assert m.match("https://www.yeastgenome.org/observable/APO:0000184").value == "apo"  # ':' is no URL boundary
    assert m.match("https://sitem.herts.ac.uk/aeru/bpdb/Reports/2404.htm").value == "bpdb"
    assert m.match("https://sitem.herts.ac.uk/aeru/bpdb/Reports/2404") is None
    assert m.match("http://www.cbioportal.org/study?id=laml_tcga_pub#summary").value == "cbio"
    assert m.match("http://rna.rega.kuleuven.be/cgi-bin/rnamods/rnashow.pl?051").value == "rna"


@pytest.mark.parametrize(
    "content_type, expected",
    [
        ('application/ld+json; profile="https://w3id.org/ro/crate/1.1"', ["https://w3id.org/ro/crate/1.1"]),
        ("application/ld+json;profile=https://w3id.org/ro/crate/1.1", ["https://w3id.org/ro/crate/1.1"]),
        ('application/ld+json; charset=utf-8; profile="http://a http://b"', ["http://a", "http://b"]),
        ("application/ld+json; charset=utf-8", []),
        ("", []),
    ],
)
def test_content_type_profiles(content_type, expected):
    from fuji_server.helper.metadata_collector import MetaDataCollector

    assert MetaDataCollector.content_type_profiles({"Content-Type": content_type}) == expected
