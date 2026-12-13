# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT
import json
import logging
from pathlib import Path

from tldextract import extract

from fuji_server.helper.namespace_matcher import NamespaceMatcher

logger = logging.getLogger(__name__)

# matchers per linked vocab index: id(index) -> (index, term matcher, namespace matcher, size of index)
_MATCHER_CACHE = {}


class LinkedVocabHelper:
    fuji_server_dir = Path(__file__).parent.parent  # project_root
    linked_vocabs_dir = fuji_server_dir / "data/linked_vocabs"

    def __init__(self, linked_vocab_index=None):
        # a new dict per helper unless an index is given (formerly a shared default dict {})
        self.linked_vocab_index = linked_vocab_index if linked_vocab_index is not None else {}
        self.linked_vocab_dict = {}
        self.namespaces = []
        self.ignore_prefixes = ["orcid", "doi", "isni", "ror", "wikipedia", "github", "arxiv"]
        # prefixes used for identifiers only so we ignore these for terms
        # unfortunately some registries include also these so they have to be ignored
        self.ignore_domain = [
            "orcid.org",
            "doi.org",
            "ror.org",
            "zenodo.org",
            "isni.org",
            "github.com",
            "arxiv.org",
            "fairsharing.org",
            "nbn-resolving.org",
        ]

    def set_linked_vocab_dict(self):
        logger.info("Setting up the vocab dict.........................")
        # a new implementation based on bioportal etc..

        for ont_reg_file in self.linked_vocabs_dir.glob("*.json"):
            with open(ont_reg_file, encoding="utf-8") as reg_file:
                reg_ontologies = json.load(reg_file)
                self.linked_vocab_dict.update(reg_ontologies)

    def split_iri(self, iri):
        ret = {}
        domainparts = extract(iri)
        if domainparts.domain == "urn" and len(iri.split(":")) > 2 and domainparts.suffix == "":
            ret["domain"] = domainparts.domain
            ret["subdomain"] = iri.split(":")[1]
        elif domainparts.suffix:
            ret["domain"] = domainparts.domain + "." + domainparts.suffix
            if domainparts.domain:
                if domainparts.subdomain:
                    ret["subdomain"] = domainparts.subdomain
                else:
                    ret["subdomain"] = "www"
        else:
            ret["domain"], ret["subdomain"] = None, None

        ret["iri"] = iri
        if domainparts.domain == "urn" and ret.get("subdomain") and domainparts.suffix == "":
            ret["path"] = iri.split("urn:" + ret.get("subdomain") + ":")[1]
        elif domainparts.domain and domainparts.suffix:
            ret["path"] = iri.split(domainparts.domain + "." + domainparts.suffix)[1]
        else:
            ret["path"] = None
        return ret

    def add_linked_vocab_index_entry(self, prefix, reg_entry):
        prefix = reg_entry.get("prefix")
        uri_regex = reg_entry.get("pattern")
        uri_format = reg_entry.get("uri_format")
        namespace = uri_format.split("$1")[0]
        self.namespaces.append(namespace)
        subjects = reg_entry.get("subjects")
        title = reg_entry.get("name")
        uriparts = self.split_iri(uri_format)
        if uriparts.get("domain") not in self.ignore_domain:
            if not self.linked_vocab_index.get(uriparts.get("domain")):
                self.linked_vocab_index[uriparts.get("domain")] = {}
            if not self.linked_vocab_index[uriparts.get("domain")].get(uriparts.get("subdomain")):
                self.linked_vocab_index[uriparts.get("domain")][uriparts.get("subdomain")] = [
                    {
                        "prefix": prefix,
                        "pattern": uriparts.get("path"),
                        "regex": uri_regex,
                        "subjects": subjects,
                        "name": title,
                        "namespace": namespace,
                    }
                ]
            else:
                self.linked_vocab_index[uriparts.get("domain")][uriparts.get("subdomain")].append(
                    {
                        "prefix": prefix,
                        "pattern": uriparts.get("path"),
                        "regex": uri_regex,
                        "subjects": subjects,
                        "name": title,
                        "namespace": namespace,
                    }
                )

    def set_linked_vocab_index(self):
        if not self.linked_vocab_dict:
            self.set_linked_vocab_dict()
        for rk, rd in self.linked_vocab_dict.items():
            if str(rd.get("prefix")).lower() not in self.ignore_prefixes:
                if isinstance(rd, dict):
                    if rd.get("uri_format"):
                        self.add_linked_vocab_index_entry(rk, rd)
                    for k, d in rd.items():
                        if isinstance(d, dict):
                            if d.get("uri_format"):
                                if not d.get("name"):
                                    # try to get the first name in dict
                                    try:
                                        for el in (*rd.values(),):
                                            if el.get("name"):
                                                d["name"] = el.get("name")
                                                break
                                    except:
                                        pass
                                self.add_linked_vocab_index_entry(rk, d)

    def _matchers(self):
        """(term matcher, namespace matcher) for the index, built once per index."""
        index = self.linked_vocab_index
        # the index may be filled after a first lookup (the default argument {} is filled by
        # set_linked_vocab_index), so its size is part of the check
        cached = _MATCHER_CACHE.get(id(index))
        if cached is not None and cached[0] is index and cached[3] == len(index):
            return cached[1], cached[2]
        term_matcher, namespace_matcher = NamespaceMatcher(), NamespaceMatcher()
        for subdomains in index.values():
            for entries in subdomains.values():
                for entry in entries:
                    namespace = entry.get("namespace")
                    if not namespace:
                        continue
                    # text after '$1' in uri_format (e.g. '$1.htm'), the index keeps it in 'pattern'
                    pattern = str(entry.get("pattern") or "")
                    suffix = pattern.split("$1", 1)[1] if "$1" in pattern else ""
                    # a term: namespace + local id, the id has to match the registry pattern (if given)
                    term_matcher.add(namespace + "$1" + suffix, entry, regex=entry.get("regex"))
                    term_matcher.add(namespace, entry)
                    # a namespace: the registered namespace or below it; namespace IRIs are looked up
                    # without trailing '/', '#' or ':' (e.g. http://identifiers.org/mp/MP:)
                    namespace_matcher.add(namespace, entry, prefix=True)
                    if namespace.endswith(":"):
                        namespace_matcher.add(namespace.rstrip(":"), entry, prefix=True)
        _MATCHER_CACHE[id(index)] = (index, term_matcher, namespace_matcher, len(index))
        return term_matcher, namespace_matcher

    def get_linked_vocab_by_iri(self, IRI, isnamespaceIRI=False):
        """Index entry (dict with prefix, name, namespace, subjects ...) of the vocabulary IRI belongs to, or None.
        isnamespaceIRI=False: IRI is a term (namespace + local id matching the registry pattern, or the namespace)
        isnamespaceIRI=True: IRI is a namespace (the registered namespace or a path below it)
        If several vocabularies match, the one with the longest namespace wins."""
        if not IRI or not isinstance(IRI, str):
            return None
        IRI = IRI.strip()
        term_matcher, namespace_matcher = self._matchers()
        if isnamespaceIRI:
            match = namespace_matcher.match(IRI.rstrip("/#:"))
        else:
            match = term_matcher.match(IRI)
        return match.value if match else None
