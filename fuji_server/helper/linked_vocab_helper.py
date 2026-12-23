# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Vocabularies of the ontology registries (data/linked_vocabs/*.json) and the lookup of IRIs in them."""

import json
import logging
import re
import threading
import urllib.parse
from pathlib import Path

from fuji_server.helper.namespace_matcher import NamespaceMatcher, normalize

logger = logging.getLogger(__name__)


class LinkedVocabIndex:
    """Vocabulary entries (dicts with prefix, name, namespace, uri_format, regex, subjects) and their matchers."""

    DEFAULT_REASON = "no semantic resource"  # of non-vocabularies given without reason

    def __init__(self, entries=(), non_vocabularies=()):
        """non_vocabularies: registered namespaces which are no semantic resources (metadata schemas, databases),
        {namespace: reason} or only the namespaces;
        their entries stay in the index, see LinkedVocabHelper.get_linked_vocab_by_iri(vocabularies_only=True)"""
        self.entries = list(entries)
        if not isinstance(non_vocabularies, dict):
            non_vocabularies = dict.fromkeys(non_vocabularies, self.DEFAULT_REASON)
        self.non_vocabularies = {normalize(namespace): reason for namespace, reason in non_vocabularies.items()}
        self.namespaces = sorted({entry["namespace"] for entry in self.entries})
        self.term_matcher, self.namespace_matcher = NamespaceMatcher(), NamespaceMatcher()
        # several registries list the same namespace: the first entry added wins, so complete namespaces
        # (ending with '/', '#' or ':') and entries with a name come first (sort is stable)
        for entry in sorted(
            self.entries, key=lambda e: (not e["namespace"].endswith(("/", "#", ":")), not e.get("name"))
        ):
            namespace = entry["namespace"]
            # a term: namespace + local id (which has to match the registry pattern, if given), text after
            # '$1' in uri_format (e.g. '$1.htm') ends it; the namespace itself counts as term too
            suffix = entry["uri_format"].split("$1", 1)[1] if "$1" in entry["uri_format"] else ""
            self.term_matcher.add(namespace + "$1" + suffix, entry, regex=entry.get("regex"))
            self.term_matcher.add(namespace, entry)
            # a namespace: the registered namespace or below it; namespace IRIs are looked up
            # without trailing '/', '#' or ':' (e.g. http://identifiers.org/mp/MP:)
            self.namespace_matcher.add(namespace, entry, prefix=True)
            if namespace.endswith(":"):
                self.namespace_matcher.add(namespace.rstrip(":"), entry, prefix=True)
            # NamespaceMatcher never uses a bare host as prefix. Local ids below it still belong to the vocabulary
            # if they match the registry pattern: the collectors derive https://www.geonames.org/3177808
            # as namespace of https://www.geonames.org/3177808/crispiano.html
            if entry.get("regex") and "/" not in normalize(namespace):
                self.namespace_matcher.add(namespace + "$1" + suffix, entry, regex=entry["regex"])

    def is_non_vocabulary(self, entry):
        return normalize(entry["namespace"]) in self.non_vocabularies

    def non_vocabulary_reason(self, entry):
        """Why this entry is no semantic resource (section of non_vocabulary_namespaces.txt); None: it is one"""
        return self.non_vocabularies.get(normalize(entry["namespace"]))

    def __len__(self):
        return len(self.entries)


class LinkedVocabHelper:
    fuji_server_dir = Path(__file__).parent.parent  # project_root
    linked_vocabs_dir = fuji_server_dir / "data/linked_vocabs"
    non_vocabularies_file = fuji_server_dir / "data/non_vocabulary_namespaces.txt"
    # prefixes and domains of identifier registries: some ontology registries list them, but they are no vocabularies
    IGNORE_PREFIXES = {"orcid", "doi", "isni", "ror", "wikipedia", "github", "arxiv"}
    IGNORE_DOMAINS = (
        "orcid.org",
        "doi.org",
        "ror.org",
        "zenodo.org",
        "isni.org",
        "github.com",
        "arxiv.org",
        "fairsharing.org",
        "nbn-resolving.org",
    )

    _default_index = None
    _default_lock = threading.Lock()

    def __init__(self, linked_vocab_index=None):
        """linked_vocab_index: a LinkedVocabIndex; None = the index of the registry files (loaded once)."""
        self.linked_vocab_index = linked_vocab_index if linked_vocab_index is not None else self.default_index()

    @classmethod
    def default_index(cls):
        """The index of the registry files in linked_vocabs_dir, built once per process."""
        if cls._default_index is None:
            with cls._default_lock:
                if cls._default_index is None:
                    cls._default_index = cls.build_index(cls.load_registries())
        return cls._default_index

    @classmethod
    def load_registries(cls):
        """All registry entries {registry.prefix: entry} of the JSON files (raw, e.g. for the F-UJI vocabulary)."""
        registries = {}
        for ont_reg_file in sorted(cls.linked_vocabs_dir.glob("*.json")):
            with open(ont_reg_file, encoding="utf-8") as reg_file:
                registries.update(json.load(reg_file))
        return registries

    @classmethod
    def load_non_vocabularies(cls):
        """{namespace: reason} of non_vocabulary_namespaces.txt: one namespace per line, lines starting with '#' are
        comments, a comment '# [reason]' gives the reason of the namespaces below it"""
        namespaces, reason = {}, LinkedVocabIndex.DEFAULT_REASON
        with open(cls.non_vocabularies_file, encoding="utf-8") as f:
            for line in map(str.strip, f):
                if line.startswith("#"):
                    section = re.match(r"#\s*\[(.+)\]", line)
                    reason = section[1].strip() if section else reason
                elif line:
                    namespaces[line] = reason
        return namespaces

    @classmethod
    def is_ignored_domain(cls, uri_format):
        host = (urllib.parse.urlsplit(uri_format).hostname or "").lower()
        return any(host == domain or host.endswith("." + domain) for domain in cls.IGNORE_DOMAINS)

    @classmethod
    def registry_entries(cls, registries):
        """Vocabulary entries of the registry dict: entries with uri_format, also those nested in an entry
        (alternative formats; without own name they get the name of the parent entry or of a sibling)."""
        for record in registries.values():
            if not isinstance(record, dict) or str(record.get("prefix")).lower() in cls.IGNORE_PREFIXES:
                continue
            candidates = [record] if record.get("uri_format") else []
            for nested in record.values():
                if isinstance(nested, dict) and nested.get("uri_format"):
                    if not nested.get("name"):
                        name = record.get("name") or next(
                            (v.get("name") for v in record.values() if isinstance(v, dict) and v.get("name")), None
                        )
                        nested = {**nested, "name": name}
                    candidates.append(nested)
            for candidate in candidates:
                uri_format = str(candidate["uri_format"])
                if cls.is_ignored_domain(uri_format):
                    continue
                yield {
                    "prefix": candidate.get("prefix"),
                    "name": candidate.get("name"),
                    "namespace": uri_format.split("$1")[0],
                    "uri_format": uri_format,
                    "regex": candidate.get("pattern"),
                    "subjects": candidate.get("subjects"),
                }

    @classmethod
    def build_index(cls, registries):
        index = LinkedVocabIndex(cls.registry_entries(registries), cls.load_non_vocabularies())
        logger.info("Linked vocabularies: %s entries, %s namespaces", len(index), len(index.namespaces))
        return index

    def get_linked_vocab_by_iri(self, IRI, isnamespaceIRI=False, vocabularies_only=False):
        """Entry (dict with prefix, name, namespace, subjects ...) of the vocabulary IRI belongs to, or None.
        isnamespaceIRI=False: IRI is a term (namespace + local id matching the registry pattern, or the namespace)
        isnamespaceIRI=True: IRI is a namespace (the registered namespace or a path below it)
        vocabularies_only=True: None if this entry is no semantic resource (non_vocabulary_namespaces.txt)
        If several vocabularies match, the one with the longest namespace wins."""
        if not IRI or not isinstance(IRI, str):
            return None
        IRI = IRI.strip()
        if isnamespaceIRI:
            match = self.linked_vocab_index.namespace_matcher.match(IRI.rstrip("/#:"))
        else:
            match = self.linked_vocab_index.term_matcher.match(IRI)
        if match is None or (vocabularies_only and self.linked_vocab_index.is_non_vocabulary(match.value)):
            return None
        return match.value
