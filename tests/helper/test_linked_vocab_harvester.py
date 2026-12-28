# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""The harvesters are tested with answers in the format of the registries, without network."""

import json

import pytest

from fuji_server.helper import linked_vocab_harvester as harvester
from fuji_server.helper.linked_vocab_helper import LinkedVocabHelper

EU = "http://publications.europa.eu/resource/authority/"
ARDC = "https://vocabs.ardc.edu.au/registry/api/resource/vocabularies"
ARDC_LDA = "https://vocabs.ardc.edu.au/repository/api/lda/ga/tenement-type"
ANSWERS = {
    "http://vocab.nerc.ac.uk/collection/": {
        "@graph": [{"@id": "http://vocab.nerc.ac.uk/collection/P01/current/", "title": "BODC Parameter Usage"}]
    },
    "https://lov.linkeddata.es/dataset/api/v2/vocabulary/list": [
        {"prefix": "foaf", "nsp": "http://xmlns.com/foaf/0.1/", "uri": "http://xmlns.com/foaf/0.1/"}
    ],
    "https://lov.linkeddata.es/dataset/api/v2/vocabulary/info": {
        "titles": [{"value": "Friend of a Friend vocabulary", "lang": "en"}],
        "descriptions": [],
        "tags": ["People", "Biology"],
    },
    "https://mmisw.org/ont/api/v0/ont": [
        {"uri": "http://ecoinformatics.org/oboe/oboe.1.0/oboe.owl", "name": "OBOE Observation Model"},
        {"uri": "http://mmisw.org/ont/GMU/Test", "name": "ignored"},
    ],
    "https://vocabularies.cessda.eu/v2/search/vocabularies": {
        "vocabularies": [
            {
                "notation": "TopicClassification",
                "titleEn": "CESSDA Topic Classification",
                "uri": "https://vocabularies.cessda.eu/vocabulary/TopicClassification",
            },
            {
                "notation": "SamplingProcedure",
                "titleEn": "Sampling Procedure",
                "uri": "http://rdf-vocabulary.ddialliance.org/cv/SamplingProcedure/2.0.2",
            },
            {"notation": "rexgroups", "uri": "null/1.0.0"},
            # as published: leading space, two versions
            {"notation": "LiSST", "uri": " https://vocabularies.cessda.eu/vocabulary/LiSST/1.0.0/1.0.1"},
        ],
        "totalPage": 1,
    },
    "https://raw.githubusercontent.com/biopragmatics/bioregistry/main/exports/registry/registry.json": {
        "geonames": {"name": "GeoNames", "pattern": r"^\d+$", "uri_format": "https://www.geonames.org/$1"},
        "_3dmet": {
            "name": "3DMET",
            "uri_format": "http://3dmet.example.org/$1",
            "providers": [{"code": "bio2rdf", "uri_format": "http://bio2rdf.org/3dmet:$1"}],
        },
        "records": {"name": "Records", "pattern": "^.+/.+$", "uri_format": "https://records.example.org/$1"},
        "handle": {"name": "Handle", "uri_format": "https://hdl.handle.net/$1"},
        "ols": {"name": "OLS", "keywords": ["registry"], "uri_format": "http://ols.example.org/ontologies/$1"},
        "obo": {"name": "OBO", "keywords": ["registry"], "uri_format": "http://obo.example.org/obo/$1"},
        "loterre": {
            "name": "Loterre",
            "keywords": ["registry", "skosmos-server"],
            "uri_format": "http://loterre.example.org/terms/$1",
        },
        "no_uri": {"name": "without URI format"},
    },
    "https://api.terminology.tib.eu/api/ontologies": {
        "_embedded": {
            "ontologies": [
                {"ontologyId": "MWO", "config": {"title": "MatWerk", "baseUris": ["http://purls.example.org/mwo#"]}},
                {
                    "ontologyId": "brick",
                    "config": {
                        "title": "Brick",
                        "baseUris": ["https://brick.example.org/a#", "https://brick.example.org/b#"],
                    },
                },
                {"ontologyId": "uberon", "config": {"title": "Uberon", "baseUris": []}},
            ]
        },
        "page": {"totalPages": 1},
    },
    ARDC_LDA + "/v2/concept.json": {
        "result": {
            "items": [
                {"_about": "http://resource.example.org/classifier/tenement/production"},
                {"_about": "http://resource.example.org/classifier/tenement/sub/lease"},
            ]
        }
    },
    ARDC_LDA + "/v1/concept.json": {"result": {"items": [{"_about": "http://old.example.org/tenement#lease"}]}},
    "https://publications.europa.eu/webapi/rdf/sparql": {
        "results": {
            "bindings": [
                {"s": {"value": EU + table}, "name": {"value": table}}
                for table in ("data-theme", "country", "country/0001", "fd_010", "pub_bind")
            ]
        }
    },
}
COAR = "https://vocabularies.coar-repositories.org/"
TEXTS = {
    COAR: f"""<a href="/">Home</a><a href="{COAR}access_rights/">Access Rights</a><a href=/about/>About</a>
        <a href={COAR}version_types/>Version Types</a><a href="{COAR}access_rights/"><p>The Access Rights ...</p></a>""",
    COAR + "access_rights/": """<title>Controlled Vocabularies for Repositories: Access Rights</title>
        <h2>Namespace URI</h2>\n<p>http://purl.org/coar/access_right/</p><h2>Vocabulary PID</h2>""",
    COAR + "version_types/": """<title>Controlled Vocabularies for Repositories: Version Types</title>
        <h2 class="h4">Namespace URI</h2><p><a href="x">http://purl.org/coar/version/</a></p>""",
    ARDC: """<vocabulary-list xmlns="http://vocabs.ands.org.au/registry/schema/2017/01/vocabulary">
        <vocabulary id="47" slug="tenement-type" title="Tenement Type" description="A &lt;br&gt; B"/>
        <vocabulary id="48" slug="external" title="Only a link"/></vocabulary-list>""",
    ARDC + "/47": f"""<vocabulary xmlns="http://vocabs.ands.org.au/registry/schema/2017/01/vocabulary" id="47">
        <version status="superseded" release-date="2017"><access-point><ap-sissvoc
            url-prefix="{ARDC_LDA.replace("https", "http")}/v1"/></access-point></version>
        <version status="superseded" release-date="2018"/>
        <version status="current" release-date="2020"><access-point><ap-sissvoc
            url-prefix="{ARDC_LDA.replace("https", "http")}/v2"/></access-point></version></vocabulary>""",
    ARDC + "/48": """<vocabulary xmlns="http://vocabs.ands.org.au/registry/schema/2017/01/vocabulary" id="48">
        <version status="current"/></vocabulary>""",
}
FILES = {
    "ISO-TC211/GOM": [
        "isotc211_GOM_harmonizedOntology/iso19115/-1/2018/catalog-v001.xml",
        "isotc211_GOM_harmonizedOntology/iso19115/2003/PortrayalCatalogueInformation.rdf",
        "isotc211_GOM_harmonizedOntology/00639/VersionUndefined/catalog-v001.xml",
    ],
    "ESIPFed/sweet": ["src/human.ttl", "src/humanComments.ttl", "alignments/sweet-qudt-mapping.ttl"],
}


EARTHPORTAL = {
    "name": [{"acronym": {"value": "LITHO"}, "name": {"value": "Lithology"}}],
    "ns": [
        {
            "g": {"value": f"http://data.bioontology.org/ontologies/{g}/submissions/3"},
            "ns": {"value": ns},
            "n": {"value": n},
        }
        for g, ns, n in (
            ("LITHO", "https://data.example.org/ncl/litho/", "456"),
            ("LITHO", "http://www.w3.org/2004/02/skos/core#", "2"),
            ("OTHER", "https://data.example.org/ncl/litho/", "400"),
            ("OTHER", "http://other.example.org/def#", "30"),
            *[("IDS", f"http://ids.example.org/voc/{i}/", "1") for i in range(9)],
        )
    ],
}


class FakeClient:
    def json(self, url, params=None, accept=None):
        if url == "https://sparql.earthportal.eu/sparql":
            return {"results": {"bindings": EARTHPORTAL["ns" if "?ns" in params["query"] else "name"]}}
        return ANSWERS[url]

    def text(self, url, params=None):
        if url in TEXTS:
            return TEXTS[url]
        return '@prefix : <http://sweetontology.net/human/> .\n<x> rdfs:label "SWEET Ontology Human" .'

    def github_files(self, repository):
        return FILES[repository]


@pytest.fixture(scope="module")
def config():
    return harvester.load_config()


@pytest.mark.parametrize(
    "source, uri_formats",
    [
        ("sdn", {"seadatanet.p01": "http://vocab.nerc.ac.uk/collection/P01/current/$1"}),
        ("lov", {"lov.foaf": "http://xmlns.com/foaf/0.1/$1"}),
        ("mmisw", {"mmisw.oboe": "http://ecoinformatics.org/oboe/oboe.1.0/oboe.owl$1"}),
        (
            "cessda",
            {
                "cessda.TopicClassification": "https://vocabularies.cessda.eu/vocabulary/TopicClassification$1",
                "cessda.SamplingProcedure": "http://rdf-vocabulary.ddialliance.org/cv/SamplingProcedure$1",
                "cessda:TopicClassification.v2": "https://vocabularies.cessda.eu/v2/vocabularies/TopicClassification$1",
                "cessda.LiSST": "https://vocabularies.cessda.eu/vocabulary/LiSST$1",
                "cessda:LiSST.v2": "https://vocabularies.cessda.eu/v2/vocabularies/LiSST$1",
            },
        ),
        ("sweet", {"sweet.sohu": "http://sweetontology.net/human/$1"}),
        (
            "bioregistry",
            {
                "bioregistry.geonames": "https://www.geonames.org/$1",
                "bioregistry.3dmet": "http://3dmet.example.org/$1",
                "bioregistry.3dmet.bio2rdf": "http://bio2rdf.org/3dmet:$1",
                "bioregistry.records": "https://records.example.org/$1",
                "bioregistry.handle": "https://hdl.handle.net/$1",
                "bioregistry.obo": "http://obo.example.org/obo/$1",
                "bioregistry.loterre": "http://loterre.example.org/terms/$1",
            },
        ),
        (
            "coar",
            {
                "coar.access_rights": "http://purl.org/coar/access_right/$1",
                "coar.version_types": "http://purl.org/coar/version/$1",
            },
        ),
        (
            "earthportal",
            {
                "earthportal.litho": "https://data.example.org/ncl/litho/$1",
                "earthportal.other": "http://other.example.org/def#$1",
                "earthportal.ids": "http://ids.example.org/voc/$1",
            },
        ),
        (
            "tib",
            {
                "tib.mwo": "http://purls.example.org/mwo#$1",
                "tib.brick": "https://brick.example.org/a#$1",
                "tib.brick.2": "https://brick.example.org/b#$1",
                "tib.uberon": None,
            },
        ),
        (
            "ardc",
            {
                "ardc.tenement-type": "http://resource.example.org/classifier/tenement/$1",
                "ardc.tenement-type.2": "http://old.example.org/tenement#$1",
                "ardc.external": None,
            },
        ),
    ],
)
def test_sources(config, source, uri_formats):
    entries = harvester.SOURCES[source](FakeClient(), config)
    assert {key: entry["uri_format"] for key, entry in entries.items()} == uri_formats
    assert all(entry["id"] == key and entry["name"] for key, entry in entries.items())


def test_iso_and_eu(config):
    iso = harvester.harvest_iso(FakeClient(), config)
    assert iso["isotc.iso:19115.iso"]["uri_format"] == "http://def.isotc211.org/19115$1"
    assert iso["isotc.iso:19115.iso2"]["uri_format"] == "http://def.isotc211.org/iso19115$1"
    assert iso["isotc.iso:00639.iso"]["name"] == "Codes for the representation of names of languages"
    assert "iso.gmd" in iso
    eu = harvester.harvest_eu(FakeClient(), config)
    assert set(eu) == {"eu.data-theme", "eu.country", "eu.eurovoc", "geonames", "geonames.www"}


def test_subjects(config):
    assert harvester.harvest_lov(FakeClient(), config)["lov.foaf"]["subjects"] == ["biological sciences"]


def test_every_source_is_tested_and_has_a_file():
    files = {
        path.stem.removesuffix("_ontologies") for path in LinkedVocabHelper.linked_vocabs_dir.glob("*_ontologies.json")
    }
    assert set(harvester.SOURCES) - set(harvester.REVIEWED_SOURCES) <= files  # new ones are reviewed first


def run(directory, config, sources, **kwargs):
    lines = []
    failed = harvester.run(sources, FakeClient(), config, directory, out=lines.append, **kwargs)
    return failed, "\n".join(lines)


def read(directory, source):
    return json.loads((directory / f"{source}_ontologies.json").read_text(encoding="utf-8"))


@pytest.fixture
def no_review(monkeypatch):
    monkeypatch.setattr(harvester, "load_rejected", lambda *args: None)


@pytest.fixture
def rejected_file(tmp_path, monkeypatch):
    path = tmp_path / "rejected_namespaces.tsv"
    path.write_text(harvester.REJECTED_HEADER + "\n", encoding="utf-8")
    monkeypatch.setattr(harvester, "REJECTED_FILE", path)
    monkeypatch.chdir(tmp_path)
    return path


def test_reviewed_source(tmp_path, config, rejected_file):
    """New namespaces are only added with accept, current entries are kept, rejected ones are removed."""
    with rejected_file.open("a", encoding="utf-8") as f:
        f.write("bioregistry\trecords.example.org\tRecords\tdataset\ntib\tgeonames.org\tonly rejected for tib\t\n")
    old = {
        "bioregistry.geonames": {"prefix": "geonames", "uri_format": "http://sws.example.org/$1"},
        "bioregistry.taxonomy": {"prefix": "taxonomy", "uri_format": "http://identifiers.org/taxonomy/$1"},
    }
    rejected = {"bioregistry.records": {"prefix": "records", "uri_format": "https://records.example.org/$1"}}
    (tmp_path / "bioregistry_ontologies.json").write_text(json.dumps(old | rejected), encoding="utf-8")
    _, report = run(tmp_path, config, ["bioregistry"], write=True)
    assert read(tmp_path, "bioregistry") == old
    assert "new namespaces, not added (--accept adds them) (4)" in report and "- geonames.org" in report
    assert "- identifiers.org/taxonomy" in report
    assert "in rejected_namespaces.tsv, removed (1)" in report
    run(tmp_path, config, ["bioregistry"], write=True, accept=True)
    entries = read(tmp_path, "bioregistry")
    assert old.items() <= entries.items()
    assert "geonames.org" in {harvester.namespace(entry) for entry in entries.values()}
    assert not {"records.example.org", "hdl.handle.net", "bio2rdf.org/3dmet:"} & {
        harvester.namespace(entry) for entry in entries.values()
    }


@pytest.mark.parametrize("path", ["vocabulary", "v2/vocabularies"])
@pytest.mark.parametrize("version", ["", "/1.0", "/4.0.0", "/4.2.3"])
def test_cessda_versions(config, path, version):
    """URLs of all versions belong to the vocabulary, also those of versions which are not listed any more."""
    registries = harvester.harvest_cessda(FakeClient(), config)
    helper = LinkedVocabHelper(LinkedVocabHelper.build_index(registries))
    iri = f"https://vocabularies.cessda.eu/{path}/TopicClassification{version}"
    assert helper.get_linked_vocab_by_iri(iri)["prefix"] == "TopicClassification"
    assert helper.get_linked_vocab_by_iri(iri, isnamespaceIRI=True, vocabularies_only=True)


def test_min_ratio_of_reviewed_sources():
    """Entries dropped by the registry are kept, so the file has more entries than the registry."""

    def entries(number):
        return {str(i): {"name": str(i), "uri_format": f"http://example.org/{i}/$1"} for i in range(number)}

    for rejected, number, too_small in ((None, 7, True), (None, 8, False), ({}, 3, True), ({}, 4, False)):
        update = harvester.Update("x", entries(number), entries(10), {}, rejected=rejected)
        assert update.too_small(0.8) is too_small


def test_missing_rejected_file(tmp_path, config, rejected_file):
    """Without rejected_namespaces.tsv the source fails, its file is not replaced."""
    rejected_file.unlink()
    (tmp_path / "bioregistry_ontologies.json").write_text("{}", encoding="utf-8")
    failed, report = run(tmp_path, config, ["bioregistry"], write=True, accept=True)
    assert failed == ["bioregistry"] and "rejected_namespaces.tsv is missing" in report
    assert read(tmp_path, "bioregistry") == {}


@pytest.mark.parametrize("source, namespace", [("tib", "purls.example.org/mwo"), ("ardc", "old.example.org/tenement")])
def test_new_source(tmp_path, config, rejected_file, source, namespace):
    """Nothing is written before the new namespaces are accepted, rejected ones are not reported again."""
    failed, report = run(tmp_path, config, [source], write=True, draft=True)
    assert not failed and "no namespace is accepted yet" in report and "without namespace, not usable (1)" in report
    assert not list(tmp_path.glob("*.json"))
    draft = (tmp_path / "new_namespaces.tsv").read_text(encoding="utf-8").splitlines()
    assert draft[0] == harvester.REJECTED_HEADER
    others = [line for line in draft[1:] if line.split("\t")[1] != namespace]
    assert len(others) == len(draft) - 2
    rejected_file.write_text("\n".join([draft[0], *others]) + "\n", encoding="utf-8")
    run(tmp_path, config, [source], write=True, accept=True)
    assert [harvester.namespace(entry) for entry in read(tmp_path, source).values()] == [namespace]
    rejected_file.write_text("\n".join(draft) + "\n", encoding="utf-8")
    assert "new namespaces, not added" not in run(tmp_path, config, [source])[1]


def test_ardc_unreadable_vocabulary(config, monkeypatch):
    """A vocabulary which cannot be read is reported, too many of them are an error."""
    more = "".join(f'<vocabulary id="{i}" slug="s{i}" title="T{i}"/>' for i in range(100, 110))
    monkeypatch.setitem(TEXTS, ARDC, TEXTS[ARDC].replace("</vocabulary-list>", more + "</vocabulary-list>"))
    for i in range(100, 110):
        monkeypatch.setitem(TEXTS, f"{ARDC}/{i}", TEXTS[ARDC + "/48"] if i < 109 else "no xml")
    entries = harvester.harvest_ardc(FakeClient(), config)
    assert entries["ardc.s109"]["name"] == "T109 (not readable)" and entries["ardc.tenement-type"]["uri_format"]
    for i in range(100, 110):
        monkeypatch.setitem(TEXTS, f"{ARDC}/{i}", "no xml")
    with pytest.raises(harvester.HarvestError):
        harvester.harvest_ardc(FakeClient(), config)


@pytest.mark.parametrize(
    "iris, expected",
    [
        (["http://a.org/x/1", "http://a.org/x/2"], ["http://a.org/x/"]),
        (["http://a.org/x/1/c1", "http://a.org/x/2/c2"], ["http://a.org/x/"]),
        (["http://a.org/x#1", "http://b.org/y/1", "no iri"], ["http://a.org/x#", "http://b.org/y/"]),
        (["http://a.org/x/1", "http://a.org/y/2", "http://a.org/y/3"], ["http://a.org/y/", "http://a.org/x/"]),
        (["http://astro.org/uat/1"], ["http://astro.org/uat/"]),
        (["http://a.org/x/1", "https://a.org/x/2"], ["http://a.org/x/", "https://a.org/x/"]),
        ([], []),
    ],
)
def test_concept_namespaces(iris, expected):
    assert harvester.concept_namespaces(iris) == expected


def test_rejected_file():
    rejected = harvester.load_rejected("bioregistry")
    assert {
        "europepmc.org/abstract/MED",
        "gepris.dfg.de/gepris/projekt",
        "ddbj.nig.ac.jp/search/entry/biosample",
    } <= rejected
    assert not {"qudt.org/vocab/unit", "catalogueoflife.org/data/taxon", "id.loc.gov/vocabulary/iso639-2"} & rejected
    assert {"w3.org/ns", "eionet.europa.eu/gemet/source"} <= harvester.load_rejected("tib")
    assert "theia-spatial" in harvester.load_rejected("earthportal")
    assert "vocabularies.coar-repositories.org" in harvester.load_rejected("ardc")
    assert harvester.load_rejected("lov") is None


def test_rejected_namespaces_are_not_in_the_lists():
    rows = [line.split("\t") for line in harvester.REJECTED_FILE.read_text(encoding="utf-8").splitlines()]
    assert "\t".join(rows[0]) == harvester.REJECTED_HEADER
    assert all(len(row) == 4 and row[3] and row[0] in harvester.REVIEWED_SOURCES for row in rows[1:])
    assert len({tuple(row[:2]) for row in rows}) == len(rows)
    for source in harvester.REVIEWED_SOURCES:
        entries = read(LinkedVocabHelper.linked_vocabs_dir, source)
        assert not harvester.load_rejected(source) & {harvester.namespace(entry) for entry in entries.values()}


def test_report_does_not_write(tmp_path, config, no_review):
    failed, report = run(tmp_path, config, ["bioregistry"])
    assert not failed and not list(tmp_path.iterdir())
    # 3dmet.example.org is a bare host without id pattern
    assert "suspicious new namespaces (1)" in report
    # hosts of ignored_hosts.txt and directories of vocabularies are left out
    assert not any(host in report for host in ("hdl.handle.net", "bio2rdf.org", "ols.example.org"))


def test_suspicious_namespaces_are_left_out(tmp_path, config, no_review):
    run(tmp_path, config, ["bioregistry"], write=True)
    assert set(read(tmp_path, "bioregistry")) == {
        f"bioregistry.{prefix}" for prefix in ("geonames", "loterre", "obo", "records")
    }
    run(tmp_path, config, ["bioregistry"], write=True, include_suspicious=True)
    assert "bioregistry.3dmet" in read(tmp_path, "bioregistry")


def test_namespaces_of_other_files_are_not_new(tmp_path, config):
    other = {"x": {"prefix": "x", "uri_format": "http://xmlns.com/foaf/0.1/$1"}}
    (tmp_path / "fuji_ontologies.json").write_text(json.dumps(other), encoding="utf-8")
    assert "new namespaces" not in run(tmp_path, config, ["lov"])[1]


def test_failed_sources_keep_their_file(tmp_path, config, monkeypatch):
    old = {f"lov.{i}": {"prefix": str(i), "uri_format": f"http://example.org/{i}/$1"} for i in range(10)}
    for source in ("lov", "cessda"):
        (tmp_path / f"{source}_ontologies.json").write_text(json.dumps(old), encoding="utf-8")
    # CESSDA answers with an empty list, LOV with 1 instead of 10 vocabularies, NERC is fine
    monkeypatch.setitem(ANSWERS, "https://vocabularies.cessda.eu/v2/search/vocabularies", {"vocabularies": []})
    failed, report = run(tmp_path, config, ["cessda", "lov", "sdn"], write=True)
    assert failed == ["cessda", "lov"]
    assert "only 1 entries instead of 10" in report
    assert read(tmp_path, "lov") == read(tmp_path, "cessda") == old
    assert "seadatanet.p01" in read(tmp_path, "sdn")
