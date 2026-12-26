# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Self-tests of the local test server (without F-UJI).

They make sure the test pages serve exactly what the F-UJI tests expect - if something
fails here, the problem is the server, not F-UJI.
"""

import pytest
import requests

from .server import negotiate, parse_accept

# Accept headers F-UJI actually sends (fuji_server.helper.request_helper.AcceptTypes)
FUJI_XML = "application/xml, text/xml;q=0.5"
FUJI_JSONLD = "application/ld+json"
FUJI_RDF = (
    "text/turtle, application/turtle, application/x-turtle;q=0.8, application/rdf+xml, "
    "text/n3;q=0.9, text/rdf+n3;q=0.9,application/ld+json"
)
FUJI_DEFAULT = "text/html, */*"


# --------------------------------------------------------------- unit: negotiate()
def test_parse_accept_q_values():
    assert parse_accept("text/html;q=0.5, application/xml") == [
        ("text/html", 0.5, 0),
        ("application/xml", 1.0, 1),
    ]


@pytest.mark.parametrize(
    ("accept", "offered", "expected"),
    [
        (FUJI_DEFAULT, ["text/html", "application/xml"], "text/html"),
        (FUJI_XML, ["text/html", "application/xml"], "application/xml"),
        (FUJI_RDF, ["text/html", "text/turtle", "application/rdf+xml"], "text/turtle"),
        (FUJI_RDF, ["text/html", "application/rdf+xml"], "application/rdf+xml"),
        (FUJI_RDF, ["text/html", "application/ld+json"], "application/ld+json"),
        ("application/xml;q=0.1, text/html", ["application/xml", "text/html"], "text/html"),
        ("application/*", ["text/html", "application/xml"], "application/xml"),
        ("text/html;q=0", ["text/html"], None),
        (None, ["text/html"], "text/html"),
        (FUJI_JSONLD, ["text/html", "application/xml"], None),
    ],
)
def test_negotiate(accept, offered, expected):
    assert negotiate(accept, offered) == expected


# ----------------------------------------------------------- integration: HTTP
def test_index_lists_records(fuji_test_server):
    r = requests.get(fuji_test_server.base_url + "/", timeout=5)
    assert r.status_code == 200
    assert "cn-datacite" in r.text
    assert "_shared" not in r.text


def test_redirect_to_trailing_slash(fuji_test_server):
    r = requests.get(fuji_test_server.base_url + "/emb-jsonld", timeout=5, allow_redirects=False)
    assert r.status_code == 301
    assert r.headers["Location"] == "/emb-jsonld/"


def test_placeholders_are_substituted(fuji_test_server):
    r = requests.get(fuji_test_server.url("emb-jsonld"), timeout=5)
    assert fuji_test_server.url("emb-jsonld") in r.text
    assert "{{" not in r.text


@pytest.mark.parametrize(
    ("record", "accept", "content_type", "marker"),
    [
        ("cn-datacite", FUJI_XML, "application/xml", "http://datacite.org/schema/kernel-4"),
        ("cn-datacite", "application/vnd.datacite.datacite+xml", "application/vnd.datacite.datacite+xml", "kernel-4"),
        ("cn-oai-dc", FUJI_XML, "application/xml", "oai_dc:dc"),
        ("cn-iso19139", FUJI_XML, "application/xml", "gmd:MD_Metadata"),
        ("cn-ddi", FUJI_XML, "application/xml", "ddi:codebook:2_5"),
        ("cn-dcat-ttl", FUJI_RDF, "text/turtle", "dcat:Dataset"),
        ("cn-dcat-rdfxml", FUJI_RDF, "application/rdf+xml", "<dcat:Dataset"),
        ("cn-schemaorg", FUJI_JSONLD, "application/ld+json", '"@type": "Dataset"'),
        ("cn-datacite", FUJI_DEFAULT, "text/html", "<html"),
        ("cn-datacite", FUJI_JSONLD, "text/html", "<html"),  # fallback: HTML
    ],
)
def test_content_negotiation(fuji_test_server, record, accept, content_type, marker):
    r = requests.get(fuji_test_server.url(record), headers={"Accept": accept}, timeout=5)
    assert r.status_code == 200
    assert r.headers["Content-Type"].startswith(content_type)
    assert r.headers["Vary"] == "Accept"
    assert marker in r.text


def test_content_negotiation_406(fuji_test_server):
    r = requests.get(fuji_test_server.url("cn-406"), headers={"Accept": FUJI_XML}, timeout=5)
    assert r.status_code == 406
    r = requests.get(fuji_test_server.url("cn-406"), headers={"Accept": FUJI_DEFAULT}, timeout=5)
    assert r.status_code == 200


def test_signposting_link_header(fuji_test_server):
    url = fuji_test_server.url("sp-datacite")
    r = requests.head(url, timeout=5)
    links = {(link["rel"], link["url"]) for link in r.links.values()} if r.links else set()
    # requests.links is keyed by rel -> only one per rel; check the raw header instead
    raw = r.headers["Link"]
    assert f'<{url}>; rel="cite-as"' in raw
    assert f'<{url}datacite.xml>; rel="describedby"; type="application/vnd.datacite.datacite+xml"' in raw
    assert f'<{url}data.csv>; rel="item"; type="text/csv"' in raw
    assert raw.count('rel="type"') == 2
    assert links  # header is parseable


def test_linked_files_resolve(fuji_test_server):
    url = fuji_test_server.url("sp-datacite")
    r = requests.get(url + "datacite.xml", timeout=5)
    assert r.status_code == 200
    assert r.headers["Content-Type"] == "application/vnd.datacite.datacite+xml"
    assert url in r.text  # identifier points to the landing page


def test_linkset(fuji_test_server):
    url = fuji_test_server.url("sp-linkset")
    r = requests.get(url + "linkset.json", timeout=5)
    assert r.headers["Content-Type"] == "application/linkset+json"
    linkset = r.json()["linkset"][0]
    assert linkset["anchor"] == url
    assert {d["type"] for d in linkset["describedby"]} == {"application/vnd.datacite.datacite+xml", "text/turtle"}


# documents served with a wrong or generic Content-Type (content_type_records.py, df-header-only)
@pytest.mark.parametrize(
    ("record", "path", "content_type", "marker"),
    [
        ("ct-describedby-rdfxml-as-xml", "dcat.rdf", "application/xml", "<rdf:RDF"),
        ("ct-describedby-xml-as-text", "datacite.xml", "text/plain", "http://datacite.org/schema/kernel-4"),
        ("ct-describedby-jsonld-is-turtle", "dcat.ttl", "text/turtle", "dcat:Dataset"),
        ("ct-describedby-html-as-rdfxml", "metadata.rdf", "application/rdf+xml", "<html>"),
        ("sp-linkset-text-plain", "linkset.json", "text/plain", '"linkset"'),
        ("sp-linkset-octet-stream", "linkset.json", "application/octet-stream", '"linkset"'),
        ("df-header-only", "sst.nc", "application/x-netcdf", "FUJI"),
    ],
)
def test_wrong_content_types_are_served(fuji_test_server, record, path, content_type, marker):
    r = requests.get(fuji_test_server.url(record, path), timeout=5)
    assert r.status_code == 200
    assert r.headers["Content-Type"].split(";")[0] == content_type
    assert marker in r.content.decode("utf-8", errors="replace")
    assert "{{" not in r.content.decode("utf-8", errors="replace")


@pytest.mark.parametrize(
    ("record", "link"),
    [
        ("ct-describedby-rdfxml-as-xml", '<link rel="describedby" type="application/xml" href="dcat.rdf">'),
        ("ct-describedby-xml-as-text", '<link rel="describedby" type="application/xml" href="datacite.xml">'),
        ("ct-describedby-jsonld-is-turtle", '<link rel="describedby" type="application/ld+json" href="dcat.ttl">'),
        ("ct-describedby-html-as-rdfxml", '<link rel="describedby" type="application/rdf+xml" href="metadata.rdf">'),
    ],
)
def test_typed_links_announce_other_types(fuji_test_server, record, link):
    """The type attribute of the link (claimed) differs from what the server sends or what the document is."""
    r = requests.get(fuji_test_server.url(record), timeout=5)
    assert link in r.text


@pytest.mark.parametrize("path", ["_shared/datacite.xml", "cn-datacite/_record.json", "../server.py", "nope/"])
def test_private_paths_are_hidden(fuji_test_server, path):
    r = requests.get(f"{fuji_test_server.base_url}/{path}", timeout=5)
    assert r.status_code == 404


def test_request_log(fuji_test_server):
    fuji_test_server.clear_log()
    requests.get(fuji_test_server.url("cn-ddi"), headers={"Accept": FUJI_XML}, timeout=5)
    (entry,) = fuji_test_server.requests_for("cn-ddi")
    assert entry.accept == FUJI_XML
    assert entry.served_file == "ddi-codebook.xml"
    assert entry.status == 200
