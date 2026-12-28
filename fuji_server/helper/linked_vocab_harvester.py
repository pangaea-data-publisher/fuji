# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Updates the vocabulary lists in fuji_server/data/linked_vocabs from the ontology registries.

    python -m fuji_server.helper.linked_vocab_harvester                  report for all sources, nothing is written
    python -m fuji_server.helper.linked_vocab_harvester -s eu lov --write  update eu_ontologies.json and lov_ontologies.json

Not part of the server: run it by hand (e.g. before a release), read the report and commit the changed files.

- a source which fails or delivers far fewer entries than before (--min-ratio) keeps its old file
- new namespaces which look like identifier services, licences ... are not written (--include-suspicious), see
  'suspicious' in data/linked_vocab_harvester.yaml
- bioregistry, tib, ardc and earthportal also contain databases, metadata schemas or portals. Their new namespaces are
  only reported. Write those which are no vocabularies to data/rejected_namespaces.tsv (--draft creates the lines) and
  add the others with --write --accept. Entries which the registry dropped are kept (their URIs are still used,
  e.g. identifiers.org/taxonomy)
- bioportal, fhir, semic, gesis and fuji_ontologies.json and bioregistry.json have no source here and are never changed
  (gesis: 3 vocabularies, the certificate chain of lod.gesis.org is incomplete)
"""

import argparse
import binascii
import html
import json
import os
import re
import sys
import xml.etree.ElementTree as ElementTree
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

import yaml
from fuji_server.helper.linked_vocab_helper import LinkedVocabHelper
from fuji_server.helper.namespace_matcher import normalize

CONFIG_FILE = LinkedVocabHelper.fuji_server_dir / "data/linked_vocab_harvester.yaml"
REJECTED_FILE = LinkedVocabHelper.fuji_server_dir / "data/rejected_namespaces.tsv"
REJECTED_HEADER = "registry\tnamespace\tname\treason"
EARTH = "earth and related environmental sciences"
REVIEWED_SOURCES = (
    "bioregistry",
    "tib",
    "ardc",
    "earthportal",
)  # new namespaces are only added with --accept, current entries are kept


class HarvestError(Exception):
    """The source answered, but not with a usable list."""


class Client:
    """HTTP access of the harvesters (replaced in the tests)."""

    def __init__(self, timeout=120):
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers["User-Agent"] = (
            "F-UJI linked vocabulary harvester (https://github.com/pangaea-data-publisher/fuji)"
        )
        retry = Retry(total=3, backoff_factor=2, status_forcelist=(429, 500, 502, 503, 504))
        self.session.mount("https://", HTTPAdapter(max_retries=retry))
        self.session.mount("http://", HTTPAdapter(max_retries=retry))

    def _get(self, url, params, accept):
        headers = {"Accept": accept}
        if url.startswith("https://api.github.com/") and os.environ.get("GITHUB_TOKEN"):
            headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]  # optional, only for the rate limit
        response = self.session.get(url, params=params, headers=headers, timeout=self.timeout)
        response.raise_for_status()
        return response

    def json(self, url, params=None, accept="application/json"):
        return self._get(url, params, accept).json()

    def text(self, url, params=None):
        response = self._get(url, params, "*/*")
        response.encoding = "utf-8"
        return response.text

    def github_files(self, repository):
        """Paths of all files of the default branch."""
        tree = self.json(f"https://api.github.com/repos/{repository}/git/trees/HEAD", {"recursive": "1"})
        if tree.get("truncated"):
            raise HarvestError(f"file list of {repository} is incomplete")
        return [entry["path"] for entry in tree["tree"] if entry["type"] == "blob"]


# ------------------------------------------------ sources: harvest_<name>(client, config) -> {id: entry}


def harvest_sdn(client, config):
    """NERC Vocabulary Server (SeaDataNet)"""
    graph = client.json(
        "http://vocab.nerc.ac.uk/collection/",
        {"_profile": "nvs", "_mediatype": "application/ld+json"},
        accept="application/ld+json",
    ).get("@graph", [])

    def text(entry, name):
        value = entry.get(name) or entry.get("dcterms:" + name) or entry.get("dce:" + name)
        value = value[0] if isinstance(value, list) and value else value
        return value.get("@value") if isinstance(value, dict) else value

    entries = {}
    for entry in graph:
        uri = str(entry.get("@id"))
        match = re.search(r"/collection/([^/]+)/current/?$", uri)
        if match:
            prefix = match[1].lower()
            entries["seadatanet." + prefix] = {
                "id": "seadatanet." + prefix,
                "prefix": prefix,
                "uri_format": uri.rstrip("/") + "/$1",
                "name": text(entry, "title"),
                "description": text(entry, "description"),
                "homepage": uri,
                "subjects": [EARTH, "oceanography"],
                "source": "http://vocab.nerc.ac.uk",
                "authority": "seadatanet",
            }
    return entries


def harvest_iso(client, config):
    """ISO/TC 211 harmonised ontologies: one directory per standard"""
    numbers = set()
    for path in client.github_files("ISO-TC211/GOM"):
        match = re.match(r"isotc211_GOM_harmonizedOntology/(?:iso)?(\d+|orphans)/(?:.*/)?catalog[^/]*\.xml$", path)
        if match:
            numbers.add(match[1])
    entries = dict(config["iso"]["fixed"]) if numbers else {}
    names = {str(number): name for number, name in config["iso"]["names"].items()}
    for number in sorted(numbers):
        orphans = number == "orphans"
        prefix = "orphans" if orphans else "iso:" + number
        directory = number if orphans or number.startswith("0") else "iso" + number
        entry = {
            "name": "Orphans" if orphans else names.get(number.lstrip("0")),
            "prefix": prefix,
            "subjects": [EARTH, "physical geography"],
            "homepage": "https://def.isotc211.org/ontologies/" + directory,
            # the part after the number, compared with '/' instead of '#': /-1/2014/CitationAnd.../CI_RoleCode
            "pattern": "^/.+",
            "source": "isotc211.org",
            "authority": "isotc",
        }
        main_id = f"isotc.{prefix}.iso"
        entries[main_id] = {**entry, "id": main_id, "uri_format": f"http://def.isotc211.org/{number}$1"}
        second = number if orphans else "iso" + number
        entries[main_id + "2"] = {
            **entry,
            "id": main_id + "2",
            "uri_format": f"http://def.isotc211.org/{second}$1",
            "sameas": main_id,
        }
    return entries


def harvest_sweet(client, config):
    """SWEET ontologies (ESIP): namespace and label are read from the Turtle files"""
    prefixes = {normalize(ns): prefix for ns, prefix in config["sweet"]["prefixes"].items()}
    entries = {}
    for path in client.github_files("ESIPFed/sweet"):
        if not re.match(r"src/[^/]+\.ttl$", path) or path.endswith("Comments.ttl"):
            continue
        turtle = client.text("https://raw.githubusercontent.com/ESIPFed/sweet/HEAD/" + path)
        namespace = re.search(r"@prefix\s+:\s+<(.*?)>", turtle)
        label = re.search(r'rdfs:label\s+"(.*?)"', turtle)
        if not namespace:
            continue
        prefix = prefixes.get(normalize(namespace[1])) or namespace[1].rstrip("/#").rsplit("/", 1)[-1]
        entries["sweet." + prefix] = {
            "id": "sweet." + prefix,
            "uri_format": namespace[1] + "$1",
            "prefix": prefix,
            "name": label[1] if label else prefix,
            "authority": "sweet",
            "source": "sweetontology.net",
            "subjects": [EARTH],
        }
    return entries


def harvest_lov(client, config):
    """Linked Open Vocabularies (one request per vocabulary for tags and description)"""
    api = "https://lov.linkeddata.es/dataset/api/v2/vocabulary/"
    subject_map = config["lov"]["subjects"]

    def first(values):
        return values[0].get("value") if values else None

    entries = {}
    for vocab in client.json(api + "list"):
        prefix, namespace = vocab.get("prefix"), vocab.get("nsp")
        if not prefix or not namespace:
            continue
        info = client.json(api + "info", {"vocab": prefix})
        key = "lov." + prefix.lower()
        entries[key] = {
            "id": key,
            "homepage": vocab.get("uri"),
            "uri_format": namespace + "$1",
            "prefix": prefix,
            "name": first(info.get("titles") or vocab.get("titles")),
            "description": first(info.get("descriptions")),
            "source": "lov.linkeddata.es",
            "authority": "lov",
            "subjects": sorted({subject_map[tag] for tag in info.get("tags") or [] if subject_map.get(tag)}),
        }
    return entries


def harvest_mmisw(client, config):
    """Marine Metadata Interoperability ontology registry"""
    entries = {}
    for ontology in client.json("https://mmisw.org/ont/api/v0/ont"):
        uri = ontology.get("uri")
        if not uri or uri in config["mmisw"]["ignore"]:
            continue
        prefix = "mmisw." + str(config["mmisw"]["prefixes"].get(uri) or binascii.crc32(uri.encode()))
        entries[prefix] = {
            "id": prefix,
            "homepage": uri,
            "uri_format": uri + "$1",
            "prefix": prefix,
            "name": ontology.get("name"),
            "source": "mmisw.org",
            "authority": "mmisw",
            "subjects": [EARTH],
        }
    return entries


def harvest_cessda(client, config):
    """CESSDA vocabulary service (search, since /v2/vocabularies-published returns an empty object)"""
    entries, page, pages = {}, 0, 1
    while page < pages:
        result = client.json("https://vocabularies.cessda.eu/v2/search/vocabularies", {"size": 100, "page": page})
        pages = result.get("totalPage") or 0
        page += 1
        for info in result.get("vocabularies") or []:
            notation, uri = info.get("notation"), str(info.get("uri")).strip()
            # some URIs end with the current version: the namespace has to match all versions
            uri = re.sub(r"(/\d+(\.\d+)+)+/?$", "", uri)
            if not notation or not uri.startswith("http"):
                continue
            key = "cessda." + notation
            entries[key] = {
                "id": key,
                "prefix": notation,
                "name": info.get("titleEn") or notation,
                "description": info.get("definitionEn"),
                "homepage": uri,
                "uri_format": uri + "$1",
                "source": "https://vocabularies.cessda.eu/",
                "authority": "cessda",
                "pattern": r"\/?(v\=)?([0-9]\.?)+",
                "subjects": ["social sciences"],
            }
            old_path, new_path = "vocabularies.cessda.eu/vocabulary/", "vocabularies.cessda.eu/v2/vocabularies/"
            if old_path in uri:
                second, second_uri = f"cessda:{notation}.v2", uri.replace(old_path, new_path)
                entries[second] = {
                    **entries[key],
                    "id": second,
                    "sameas": key,
                    "homepage": second_uri,
                    "uri_format": second_uri + "$1",
                }
    return entries


def harvest_bioregistry(client, config):
    """Bioregistry: the URI formats of an entry (also for RDF) and those of its providers. Directories of vocabularies
    (keyword 'registry', this includes the Metaregistry) are left out, but not the servers which publish the terms"""
    exports = "https://raw.githubusercontent.com/biopragmatics/bioregistry/main/exports/"
    registry = client.json(exports + "registry/registry.json")
    subject_map = config["bioregistry"]["subjects"]
    no_directories = config["bioregistry"].get("no_directories") or []
    entries = {}
    for key, record in registry.items():
        prefix = record.get("prefix") or key.lstrip("_")
        keywords = set(record.get("keywords") or [])
        if "registry" in keywords and "skosmos-server" not in keywords and prefix not in no_directories:
            continue
        formats = [(None, record.get("uri_format")), ("rdf", record.get("rdf_uri_format"))]
        formats += [(provider.get("code"), provider.get("uri_format")) for provider in record.get("providers") or []]
        subjects = sorted({subject_map[k] for k in record.get("keywords") or [] if subject_map.get(k)})
        main_id, seen = "bioregistry." + prefix, set()
        for code, uri_format in formats:
            if not uri_format or "$1" not in uri_format or uri_format in seen:
                continue
            entry_id = f"{main_id}.{code}" if seen else main_id
            entry = {
                "id": entry_id,
                "homepage": record.get("homepage"),
                "prefix": prefix,
                "name": record.get("name"),
                "uri_format": uri_format,
                "source": "bioregistry.io",
                "subjects": subjects or ["biological sciences"],
                "authority": code if seen else "bioregistry",
            }
            if seen:
                entry["sameas"] = main_id
            if record.get("pattern"):
                entry["pattern"] = record["pattern"]
            seen.add(uri_format)
            entries[entry_id] = entry
    return entries


def harvest_eu(client, config):
    """Authority tables of the Publications Office of the EU, with EuroVoc and GeoNames (both listed in DCAT-AP)"""
    base = "http://publications.europa.eu/resource/authority/"
    query = f"""
        PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
        PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
        SELECT ?s (MIN(STR(?l)) AS ?name) WHERE {{
          ?s a skos:ConceptScheme . ?s skos:prefLabel|rdfs:label ?l .
          FILTER(LANG(?l) IN ('en',''))
          FILTER(STRSTARTS(STR(?s), '{base}'))
        }} GROUP BY ?s ORDER BY ?s"""
    result = client.json(
        "https://publications.europa.eu/webapi/rdf/sparql",
        {"query": query, "format": "application/sparql-results+json"},
        accept="application/sparql-results+json",
    )
    entries = {}
    for row in result["results"]["bindings"]:
        uri = row["s"]["value"].rstrip("/")
        table = uri[len(base) :]
        # sub-schemes (country/0001) belong to their table, fd_* and pub_* are internal tables without a proper name
        if not table or "/" in table or table.startswith(("fd_", "pub_")):
            continue
        entries["eu." + table] = {
            "id": "eu." + table,
            "prefix": "eu." + table,
            "name": "EU Vocabularies: " + row["name"]["value"],
            "homepage": "https://op.europa.eu/en/web/eu-vocabularies/dataset/-/resource?uri="
            "http://publications.europa.eu/resource/dataset/" + table,
            "uri_format": uri + "/$1",
            "subjects": config["eu"]["subjects"].get(table, []),
            "source": "https://op.europa.eu/en/web/eu-vocabularies",
            "authority": "eu",
        }
    return {**entries, **config["eu"]["fixed"]} if entries else {}


def harvest_coar(client, config):
    """Controlled Vocabularies for Repositories (COAR): the namespace is only given on the page of each vocabulary"""
    base = "https://vocabularies.coar-repositories.org/"
    entries = {}
    for path in dict.fromkeys(re.findall(re.escape(base) + r"([\w-]+)/", client.text(base))):
        page = client.text(f"{base}{path}/")
        title = re.search(r"<title>(?:[^<]*:)?\s*([^<]+?)\s*</title>", page)
        namespace = re.search(r"Namespace URI\s+(https?://\S+)", html.unescape(re.sub(r"<[^>]+>", " ", page)))
        if namespace:
            entries["coar." + path] = {
                "id": "coar." + path,
                "prefix": "coar." + path,
                "name": "COAR " + (title[1] if title else path),
                "homepage": f"{base}{path}/",
                "uri_format": namespace[1] + "$1",
                "source": base,
                "authority": "coar",
                "subjects": [],
            }
    return entries


def harvest_tib(client, config):
    """TIB Terminology Service (OLS): the base URIs of the ontologies, there may be several"""
    entries, page, pages = {}, 0, 1
    while page < pages:
        result = client.json("https://api.terminology.tib.eu/api/ontologies", {"size": 50, "page": page})
        pages = result["page"]["totalPages"]
        page += 1
        for ontology in result.get("_embedded", {}).get("ontologies") or []:
            info = ontology.get("config") or {}
            main_id = "tib." + ontology["ontologyId"].lower()
            uris = list(dict.fromkeys(uri.strip() for uri in info.get("baseUris") or [] if uri and "://" in uri))
            for number, uri in enumerate(uris or [None], 1):
                entry_id = main_id if number == 1 else f"{main_id}.{number}"
                entries[entry_id] = {
                    "id": entry_id,
                    "prefix": info.get("preferredPrefix") or ontology["ontologyId"],
                    "name": info.get("title") or ontology["ontologyId"],
                    "description": info.get("description"),
                    "homepage": info.get("homepage"),
                    "uri_format": uri and uri + "$1",  # None: only reported
                    "source": "https://terminology.tib.eu/",
                    "authority": "tib",
                    "subjects": [],
                }
                if number > 1:
                    entries[entry_id]["sameas"] = main_id
    return entries


def concept_namespaces(iris):
    """Namespaces of the concepts of one vocabulary: per scheme and host the common beginning of their IRIs up to a '/' or '#'.
    If they only have the host in common: the most frequent namespaces (at most 5)."""
    parents = {}
    for iri in iris:
        match = re.match(r"((https?://[^/#?]+)/(?:.*[/#])?)[^/#]+[/#]?$", iri)
        if match:
            parents.setdefault(match[2].lower(), []).append(match[1])
    namespaces = []
    for uris in parents.values():
        common = re.match(r".*[/#]", os.path.commonprefix(uris))[0]
        if common.count("/") > 3 or "#" in common:
            namespaces.append(common)
        else:
            namespaces += [uri for uri, _count in Counter(uris).most_common(5)]
    return namespaces


def harvest_ardc(client, config):
    """Research Vocabularies Australia (ARDC). The registry does not know the namespaces, they are derived from the
    first concepts of the current and of the oldest version (the namespace may have changed)."""
    api = "https://vocabs.ardc.edu.au/registry/api/resource/vocabularies"

    def elements(xml, name):
        return [e for e in ElementTree.fromstring(xml.encode("utf-8")).iter() if e.tag.rsplit("}", 1)[-1] == name]

    def concept_iris(version):
        for access_point in version.iter():
            if access_point.tag.endswith("}ap-sissvoc"):
                url = access_point.get("url-prefix").replace("http://", "https://", 1) + "/concept.json"
                items = client.json(url, {"_pageSize": 50})["result"].get("items") or []
                items = items if isinstance(items, list) else [items]
                return [item.get("_about") if isinstance(item, dict) else str(item) for item in items]
        return []

    def details(vocabulary):
        """(namespaces, number of failed requests)"""
        namespaces, failed = [], 0
        try:
            versions = elements(
                client.text(f"{api}/{vocabulary.get('id')}", {"includeAccessPoints": "true"}), "version"
            )
        except Exception:  # one unreadable vocabulary must not stop the others
            return [], 1
        versions.sort(key=lambda v: (v.get("status") != "current", v.get("release-date") or ""))
        for version in versions[:2]:
            try:
                namespaces += concept_namespaces([iri for iri in concept_iris(version) if iri])
            except Exception:
                failed += 1
        return list(dict.fromkeys(namespaces)), failed

    vocabularies = elements(client.text(api), "vocabulary")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = []
        for result in pool.map(details, vocabularies):
            results.append(result)
            if len(results) % 50 == 0:
                print(f"ardc: {len(results)} of {len(vocabularies)} vocabularies", file=sys.stderr, flush=True)
    if sum(1 for _namespaces, failed in results if failed) > 0.2 * len(vocabularies):
        raise HarvestError("more than 20 % of the vocabularies could not be read")
    entries, known = {}, set()
    for vocabulary, (namespaces, failed) in zip(vocabularies, results, strict=True):
        main_id = "ardc." + vocabulary.get("slug")
        # several vocabularies may share a namespace (e.g. the GCMD keywords): one entry is enough
        new = [uri for uri in namespaces if normalize(uri) not in known]
        known.update(normalize(uri) for uri in new)
        for number, uri in enumerate(new or ([] if namespaces else [None]), 1):
            entry_id = main_id if number == 1 else f"{main_id}.{number}"
            entries[entry_id] = {
                "id": entry_id,
                "prefix": vocabulary.get("acronym") or vocabulary.get("slug"),
                "name": (vocabulary.get("title") or main_id) + (" (not readable)" if failed and not uri else ""),
                "description": re.sub(r"<[^>]+>|\s+", " ", vocabulary.get("description") or "").strip(),
                "homepage": f"https://vocabs.ardc.edu.au/viewById/{vocabulary.get('id')}",
                "uri_format": uri and uri + "$1",  # None: only reported
                "source": "https://vocabs.ardc.edu.au/",
                "authority": "ardc",
                "subjects": [],
            }
            if number > 1:
                entries[entry_id]["sameas"] = main_id
    return entries


def harvest_earthportal(client, config):
    """EarthPortal (OntoPortal): the REST API needs a key, the SPARQL endpoint does not. Each ontology is a graph, its
    namespaces are those of its concepts and classes. Imported terms of other ontologies are mostly rare: only
    namespaces with at least 20 terms or 20 % of the terms are used."""

    def query(sparql):
        result = client.json(
            "https://sparql.earthportal.eu/sparql",
            {"query": sparql, "format": "application/sparql-results+json"},
            accept="application/sparql-results+json",
        )
        return [{key: value["value"] for key, value in row.items()} for row in result["results"]["bindings"]]

    titles = query("""
        PREFIX omv: <http://omv.ontoware.org/2005/05/ontology#>
        SELECT ?acronym ?name WHERE {
          GRAPH <http://data.bioontology.org/metadata/Ontology> { ?o omv:acronym ?acronym ; omv:name ?name }
        }""")
    names = {row["acronym"]: row["name"] for row in titles}
    rows = query("""
        PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
        PREFIX owl: <http://www.w3.org/2002/07/owl#>
        SELECT ?g ?ns (COUNT(DISTINCT ?c) AS ?n) WHERE {
          GRAPH ?g { VALUES ?t { skos:Concept owl:Class } ?c a ?t FILTER(isIRI(?c)) }
          BIND(REPLACE(STR(?c), "[^/#]+[/#]?$", "") AS ?ns)
        } GROUP BY ?g ?ns ORDER BY DESC(?n) LIMIT 10000""")
    ontologies = {}
    for row in rows:
        match = re.search(r"/ontologies/([^/]+)/submissions/", row["g"])
        if match and row.get("ns", "").startswith("http"):
            ontologies.setdefault(match[1], Counter())[row["ns"]] += int(row["n"])
    entries, known = {}, set()
    for acronym, counts in ontologies.items():
        total = sum(counts.values())
        namespaces = [ns for ns, number in counts.most_common() if number >= 20 or number >= 0.2 * total]
        if not namespaces:  # each term has its own 'directory' (.../<id>/current)
            namespaces = concept_namespaces([ns + "x" for ns in counts])
        main_id, number = "earthportal." + acronym.lower(), 0
        for uri in namespaces:
            if normalize(uri) in known:
                continue
            known.add(normalize(uri))
            number += 1
            entry_id = main_id if number == 1 else f"{main_id}.{number}"
            entries[entry_id] = {
                "id": entry_id,
                "prefix": acronym,
                "name": names.get(acronym, acronym),
                "homepage": "https://earthportal.eu/ontologies/" + acronym,
                "uri_format": uri + "$1",
                "source": "https://earthportal.eu/",
                "authority": "earthportal",
                "subjects": [EARTH],
            }
            if number > 1:
                entries[entry_id]["sameas"] = main_id
    return entries


SOURCES = {
    name[len("harvest_") :]: function for name, function in list(globals().items()) if name.startswith("harvest_")
}


# ---------------------------------------------------------------- comparison with the current file


def namespace(entry):
    return normalize(str(entry["uri_format"]).split("$1")[0])


class Update:
    """Harvested entries of a source compared with its current file. Added and removed namespaces are those which
    no other registry file has (known_elsewhere): only these change the results of F-UJI."""

    def __init__(
        self,
        source,
        harvested,
        current,
        config,
        non_vocabularies=(),
        known_elsewhere=(),
        include_suspicious=False,
        rejected=None,
        accept=False,
    ):
        self.source = source
        self.reviewed = rejected is not None
        # hosts of ignored_hosts.txt: the server does not use these entries either
        self.harvested = {
            k: v
            for k, v in harvested.items()
            if v.get("uri_format") and not LinkedVocabHelper.is_ignored_domain(v["uri_format"])
        }
        self.without_namespace = sorted(v["name"] for v in harvested.values() if not v.get("uri_format"))
        self.current = current
        old = {namespace(e) for e in current.values() if e.get("uri_format")}
        new = {namespace(e): e for e in self.harvested.values()}
        excluded = {normalize(ns) for ns in non_vocabularies}
        words = [str(word).lower() for word in config.get("suspicious") or []]

        def is_suspicious(ns, entry):
            # compared with a trailing '/', so that a whole host can be given: '/x.com/'
            return any(word in "/" + ns.lower() + "/" for word in words) or ("/" not in ns and not entry.get("pattern"))

        self.added = sorted(set(new) - old - excluded - set(known_elsewhere))
        self.suspicious = [ns for ns in self.added if is_suspicious(ns, new[ns])]
        self.removed = sorted(old - set(new) - set(known_elsewhere))
        # lines of non_vocabulary_namespaces.txt which may be obsolete now
        self.removed_excluded = [ns for ns in self.removed if ns in excluded]
        skip = set() if include_suspicious else set(self.suspicious)
        self.entries = {k: v for k, v in sorted(self.harvested.items()) if namespace(v) not in skip}
        self.unreviewed, self.kept, self.rejected = [], [], []
        if rejected is not None:
            self._apply_rejected(rejected, accept)

    def _apply_rejected(self, rejected, accept):
        """rejected: namespaces which are never added and are removed from the current entries. The other current
        entries stay, the other new namespaces are only added with accept."""
        new = [ns for ns in self.added if ns not in rejected]
        self.added, self.unreviewed = (new, []) if accept else ([], new)
        self.suspicious, self.removed_excluded = [], []
        self.kept, self.removed = self.removed, []
        accepted = set(self.added)
        entries = {k: v for k, v in self.current.items() if namespace(v) not in rejected}
        self.rejected = sorted({namespace(v) for v in self.current.values()} - {namespace(v) for v in entries.values()})
        for key, entry in self.harvested.items():
            if namespace(entry) in accepted:
                number, new_key = 1, key
                while new_key in entries:  # the id is used by a current entry with another namespace
                    number += 1
                    new_key = f"{key}.{number}"
                entries[new_key] = {**entry, "id": new_key}
        self.entries = dict(sorted(entries.items()))

    def draft(self):
        """Lines for rejected_namespaces.tsv with the unreviewed namespaces"""
        names = {}
        for entry in self.harvested.values():
            names.setdefault(namespace(entry), []).append(str(entry.get("name")))
        return ["{}\t{}\t{}\t".format(self.source, ns, " | ".join(dict.fromkeys(names[ns]))) for ns in self.unreviewed]

    def too_small(self, min_ratio):
        """Reviewed sources keep their entries, also those the registry dropped: they need only half of the ratio"""
        if self.reviewed:
            min_ratio /= 2
        return not self.harvested or len(self.harvested) < min_ratio * len(self.current)

    def report(self, limit=20):
        def block(title, values):
            if not values:
                return []
            shown = values if not limit or len(values) <= limit else values[:limit]
            rest = [f"- ... {len(values) - len(shown)} more (--limit 0 shows all)"] if len(shown) < len(values) else []
            return [f"\n**{title} ({len(values)})**", *[f"- {value}" for value in shown], *rest]

        lines = [f"\n## {self.source}: {len(self.current)} -> {len(self.entries)} entries"]
        suspicious = set(self.suspicious)
        lines += block("suspicious new namespaces", self.suspicious)
        lines += block("other new namespaces", [ns for ns in self.added if ns not in suspicious])
        lines += block("removed namespaces", self.removed)
        lines += block("removed, but still in non_vocabulary_namespaces.txt", self.removed_excluded)
        lines += block("new namespaces, not added (--accept adds them)", self.unreviewed)
        lines += block("current namespaces in rejected_namespaces.tsv, removed", self.rejected)
        lines += block("not in the registry any more, kept", self.kept)
        lines += block("without namespace, not usable", self.without_namespace)
        return "\n".join(lines)


def namespaces_of_other_files(directory, path):
    found = set()
    for other in Path(directory).glob("*.json"):
        if other != path:
            registries = json.loads(other.read_text(encoding="utf-8"))
            found.update(normalize(entry["namespace"]) for entry in LinkedVocabHelper.registry_entries(registries))
    return found


def load_rejected(source):
    """Rejected namespaces of the source in data/rejected_namespaces.tsv, None for sources which are not reviewed."""
    if source not in REVIEWED_SOURCES:
        return None
    if not REJECTED_FILE.exists():
        raise HarvestError(f"{REJECTED_FILE.name} is missing")
    rows = [line.split("\t") for line in REJECTED_FILE.read_text(encoding="utf-8").splitlines()]
    return {row[1].strip() for row in rows if len(row) > 1 and row[0].strip() == source}


def load_config():
    with open(CONFIG_FILE, encoding="utf-8") as f:
        return yaml.safe_load(f)


def run(
    sources,
    client,
    config,
    directory,
    write=False,
    min_ratio=0.8,
    include_suspicious=False,
    limit=20,
    draft=False,
    accept=False,
    out=print,
):
    """Harvests the sources, returns the names of those which failed (their files are unchanged)."""
    failed, drafts = [], []
    non_vocabularies = LinkedVocabHelper.load_non_vocabularies()
    for source in sources:
        path = Path(directory) / f"{source}_ontologies.json"
        current = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        try:
            harvested = SOURCES[source](client, config)
            known = namespaces_of_other_files(directory, path)
            rejected = load_rejected(source)
            update = Update(
                source, harvested, current, config, non_vocabularies, known, include_suspicious, rejected, accept
            )
            if update.too_small(min_ratio):
                raise HarvestError(f"only {len(update.harvested)} entries instead of {len(current)}")
        except Exception as e:
            failed.append(source)
            out(f"\n## {source}: FAILED, file unchanged ({len(current)} entries)\n{type(e).__name__}: {e}")
            continue
        out(update.report(limit))
        drafts += update.draft()
        if write and not update.entries:
            out("\nnothing to write, no namespace is accepted yet (--accept)")
        elif write:
            temporary = path.with_suffix(".tmp")
            temporary.write_text(
                json.dumps(update.entries, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8"
            )
            temporary.replace(path)
            out(f"\nwritten: {path.name}")
    if draft and drafts:
        draft_file = Path("new_namespaces.tsv").resolve()
        draft_file.write_text("\n".join([REJECTED_HEADER, *drafts]) + "\n", encoding="utf-8")
        out(f"\nnew namespaces: {draft_file}\nCopy the lines which are no vocabularies to {REJECTED_FILE.name}")
    if not write:
        out("\nNothing written (use --write).")
    return failed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-s", "--source", nargs="+", choices=sorted(SOURCES), default=sorted(SOURCES))
    parser.add_argument("--write", action="store_true", help="write the files (default: only report)")
    parser.add_argument("--min-ratio", type=float, default=0.8, help="refuse a source with fewer entries (default 0.8)")
    parser.add_argument("--include-suspicious", action="store_true", help="also write suspicious new namespaces")
    parser.add_argument(
        "--accept",
        action="store_true",
        help="add all new namespaces which are not in rejected_namespaces.tsv (" + ", ".join(REVIEWED_SOURCES) + ")",
    )
    parser.add_argument(
        "--draft", action="store_true", help="write the new namespaces of these sources to new_namespaces.tsv"
    )
    parser.add_argument("--limit", type=int, default=20, help="lines per list in the report (0: all)")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    failed = run(
        args.source,
        Client(),
        load_config(),
        LinkedVocabHelper.linked_vocabs_dir,
        write=args.write,
        min_ratio=args.min_ratio,
        include_suspicious=args.include_suspicious,
        limit=args.limit,
        draft=args.draft,
        accept=args.accept,
    )
    if failed:
        print("\nFailed sources: " + ", ".join(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
