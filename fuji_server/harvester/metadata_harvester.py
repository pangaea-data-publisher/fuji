# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT
import asyncio
import copy
import enum
import functools
import hashlib
import io
import json
import logging
import mimetypes
import os
import re
import urllib
import warnings
from urllib.parse import urlparse

import extruct
import rdflib
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning
from pyRdfa import pyRdfa
from rapidfuzz import fuzz
from tldextract import extract

from fuji_server.helper.compatibility_helper import CompatibiltyHelper
from fuji_server.helper.identifier_helper import IdentifierHelper
from fuji_server.helper.metadata_collector import (
    EVIDENCE_DECLARED,
    EVIDENCE_ROOT,
    MetaDataCollector,
    MetadataFormats,
    MetadataOfferingMethods,
    MetadataSources,
)
from fuji_server.helper.metadata_collector_csl import MetaDataCollectorCSL
from fuji_server.helper.metadata_collector_datacite import MetaDataCollectorDatacite
from fuji_server.helper.metadata_collector_dublincore import MetaDataCollectorDublinCore
from fuji_server.helper.metadata_collector_highwire_eprints import MetaDataCollectorHighwireEprints
from fuji_server.helper.metadata_collector_microdata import MetaDataCollectorMicroData
from fuji_server.helper.metadata_collector_opengraph import MetaDataCollectorOpenGraph
from fuji_server.helper.metadata_collector_ore_atom import MetaDataCollectorOreAtom
from fuji_server.helper.metadata_collector_rdf import MetaDataCollectorRdf
from fuji_server.helper.metadata_collector_xml import MetaDataCollectorXML
from fuji_server.helper.metadata_helper import MetadataHelper
from fuji_server.helper.metadata_mapper import Mapper
from fuji_server.helper.preprocessor import Preprocessor
from fuji_server.helper.request_helper import (
    AcceptTypes,
    RequestHelper,
    allow_auth_host,
    get_request_context,
    restrict_auth_hosts,
    status_reason,
)
from fuji_server.helper.signposting_helper import SignpostingHelper

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

# maximum number of metadata sources (collectors) retrieved concurrently per harvester call
MAX_PARALLEL_METADATA_REQUESTS = int(os.environ.get("FUJI_MAX_PARALLEL_METADATA_REQUESTS", "6"))


class LandingPageState(enum.Enum):
    """What the response to the (resolved) input URL is, see MetadataHarvester.classify_landing_response()."""

    ACCESSIBLE = "accessible"  # 200, 203: the landing page
    TOMBSTONE = "tombstone"  # 410: the resource is gone, the page may still describe it
    NOT_DELIVERED = "not_delivered"  # 202: nothing delivered yet, mostly an anti-bot challenge
    AUTH_REQUIRED = "auth_required"  # 401, 402, 403
    INVALID_PID = "invalid_pid"  # the PID resolves to a placeholder of the PID system
    ERROR = "error"  # no response, 404, 5xx ...


class MetadataHarvester:
    LOG_SUCCESS = 25
    LOG_FAILURE = 35

    signposting_relation_types = SignpostingHelper.signposting_relation_types

    def __init__(
        self,
        uid,
        use_datacite=True,
        logger=None,
        auth_token=None,
        auth_token_type="Basic",
        allowed_harvesting_methods=None,
        allowed_metadata_standards=None,
        metric_version=0,
        use_headless_browser=True,
        resolve_pids=True,
    ):
        self.metric_version = metric_version
        ##### helper
        self.ch = CompatibiltyHelper(metric_version=metric_version)  # TODO: move to metric helper
        self.metadata_helper = MetadataHelper()

        uid_bytes = uid.encode("utf-8")
        self.test_id = hashlib.sha1(uid_bytes).hexdigest()
        if isinstance(uid, str):
            uid = uid.strip()
        self.id = self.input_id = uid
        if logger:
            self.logger = logger
        else:
            self.logger = logging.getLogger(self.test_id)
        # assessment logger: signposting messages have to appear in the report
        self.signposting_helper = SignpostingHelper(metric_version=metric_version, logger_inst=self.logger)
        self.auth_token = auth_token
        self.auth_token_type = auth_token_type
        self.landing_html = None
        self.landing_url = None
        self.landing_origin = None
        self.landing_domain = None
        self.landing_page_status = None
        self.landing_page_state = None
        self.isLandingPageAccessible = False
        self.landing_redirect_list = []  # urlsvisited during redirects
        self.landing_redirect_status_list = []  # list with stati
        self.landing_content_type = None
        # content types of the landing page response on three levels (see mime_helper), recorded only:
        # the decisions (HTML or not ...) are still based on landing_content_type
        self.landing_declared_content_type = None  # Content-Type header without parameters
        self.landing_detected_content_types = []  # what the content itself shows
        self.landing_content_type_conflict = False  # declared type contradicts the detected one
        self.landing_headers = {}
        self.origin_url = None
        self.pid_url = None
        self.redirect_url = None  # usually the landing page url
        self.repeat_pid_check = False
        self.related_resources = []
        self.metadata_merged = {}
        self.typed_links = []
        self.STANDARD_PROTOCOLS = Preprocessor.get_standard_protocols()
        # elements which need to be there
        self.reference_elements = Mapper.REFERENCE_METADATA_LIST.value.copy()
        self.valid_pid_types = IdentifierHelper.VALID_PIDS
        self.namespace_uri = []
        self.metadata_sources = []
        self.metadata_unmerged = []
        self.pid_scheme = None
        self.linked_namespace_uri = {}
        self.use_datacite = use_datacite
        self.is_html_page = False
        # Do something with this
        self.pid_collector = {}
        logging.addLevelName(self.LOG_SUCCESS, "SUCCESS")
        logging.addLevelName(self.LOG_FAILURE, "FAILURE")
        # set allowed methods for metadata harvesting
        # acronyms of the allowed methods (the metrics config passes enum members; formerly compared with
        # acronyms, so a metrics file which restricted the methods disabled all of them)
        self.allowed_harvesting_methods = [i.acronym() for i in MetaDataCollector.getEnumMethodNames()]
        if allowed_harvesting_methods:
            if all(isinstance(x, enum.Enum) for x in allowed_harvesting_methods):
                self.allowed_harvesting_methods = [x.acronym() for x in allowed_harvesting_methods]
        self.allowed_metadata_standards = None
        if allowed_metadata_standards:
            if isinstance(allowed_metadata_standards, list):
                self.allowed_metadata_standards = allowed_metadata_standards
        self.COMMUNITY_METADATA_STANDARDS = Preprocessor.get_metadata_standards()
        self.COMMUNITY_METADATA_STANDARDS_NAMES = {
            k: v.get("title") for k, v in self.COMMUNITY_METADATA_STANDARDS.items()
        }
        self.use_headless_browser = use_headless_browser
        self.resolve_pids = resolve_pids

    def share_auth_token(self, collector):
        """Pass the auth token to a collector whose URL may point to any host. The RequestHelper only
        sends it to hosts registered via allow_auth_host(), which requires an active request_context -
        without one the token would go to every requested host, therefore it is not shared then."""
        if self.auth_token and get_request_context() is not None:
            collector.set_auth_token(self.auth_token, self.auth_token_type)

    def is_harvesting_method_allowed(self, method):
        if isinstance(method, MetadataOfferingMethods):
            method = method.value.get("acronym")
        if method in self.allowed_harvesting_methods:
            return True
        else:
            return False

    def add_metadata_source(self, source):
        try:
            self.metadata_sources.append((source.name, source.value.get("method")))
        except Exception as e:
            self.logger.debug(f"Could not add metadata source -: {e}")

    # licence documents (rights fields often carry the licence URL, e.g. dc:rights, DataCite rightsList)
    LICENSE_URL_PATTERN = re.compile(
        r"^https?://(www\.)?(creativecommons\.org/(licenses|licences|publicdomain)/|opendatacommons\.org/licenses/"
        r"|opensource\.org/licenses?/|spdx\.org/licenses/|gnu\.org/licenses/)",
        re.IGNORECASE,
    )
    # access rights vocabularies (OpenAIRE / info:eu-repo, COAR, EU access-right authority table)
    ACCESS_RIGHTS_PATTERN = re.compile(
        r"^(info:eu-repo/semantics/\w+Access$|https?://purl\.org/coar/access_right/"
        r"|https?://publications\.europa\.eu/resource/authority/access-right/)",
        re.IGNORECASE,
    )

    @classmethod
    def is_license_value(cls, value):
        if not isinstance(value, str):
            return False
        value = value.strip()
        if cls.LICENSE_URL_PATTERN.match(value):
            return True
        # URLs of the SPDX licence list (seeAlso), only if the list is loaded already
        for licence in Preprocessor.all_licenses or []:
            if value.rstrip("/") in [str(u).rstrip("/") for u in licence.get("seeAlso") or []]:
                return True
        return False

    # Creative Commons licences given as short form or name (CC BY 4.0, CC-BY-NC-SA, CC0, Creative Commons Zero ...)
    CC_TEXT_PATTERN = re.compile(
        r"^(cc[ _-]?0|cc[ _-]?by(?:[ _-](?:sa|nc|nd))*)(?:[ _-]?v?(\d\.\d))?(?:[ _-]?(?:international|intl|igo))?$"
        r"|^creative commons (?:attribution|zero|cc0)\b",
        re.IGNORECASE,
    )
    # Creative Commons licence URLs: .../licenses/by-nc/4.0/, .../publicdomain/zero/1.0/
    CC_URL_PATTERN = re.compile(
        r"^https?://(?:www\.)?creativecommons\.org/(?:licen[cs]es/([a-z-]+)|publicdomain/(zero))/(\d\.\d)",
        re.IGNORECASE,
    )
    _license_index = (None, {})  # (SPDX licence list, {normalised name or id: licenseId})

    @staticmethod
    def _normalise_licence_text(value):
        return re.sub(r"\s+", " ", str(value)).strip().strip(".").lower()

    @classmethod
    def _spdx_index(cls):
        licenses = Preprocessor.all_licenses
        if not licenses:
            licenses, _names = Preprocessor.get_licenses()
        cached, index = cls._license_index
        if cached is not licenses:
            index = {}
            for licence in licenses or []:
                for key in (licence.get("name"), licence.get("licenseId")):
                    if key:
                        index.setdefault(cls._normalise_licence_text(key), licence.get("licenseId"))
            cls._license_index = (licenses, index)
        return index

    @classmethod
    def license_key(cls, value):
        """SPDX id (or CC-... id) of a licence given as URL or text, None if it is not clearly a licence."""
        if not isinstance(value, str) or not value.strip():
            return None
        value = value.strip()
        match = cls.CC_URL_PATTERN.match(value)
        if match:
            kind = "CC0" if match[2] else "CC-" + match[1].upper()
            return f"{kind}-{match[3]}"
        if "://" in value:
            ul = value.rstrip("/")
            if "spdx.org/licenses/" in ul:
                return ul.rsplit("/", 1)[-1].replace(".html", "") or None
            for licence in Preprocessor.all_licenses or []:
                if ul in [str(u).rstrip("/") for u in licence.get("seeAlso") or []]:
                    return licence.get("licenseId")
            return None
        index = cls._spdx_index()
        # "Creative Commons Attribution 4.0 International (CC-BY-4.0)": the text or the part in brackets
        candidates = [value]
        bracket = re.match(r"^(.*?)\s*\(([^()]+)\)\s*$", value)
        if bracket:
            candidates += [bracket[1], bracket[2]]
        for candidate in candidates:
            key = index.get(cls._normalise_licence_text(candidate))
            if key:
                return key
        for candidate in candidates:
            match = cls.CC_TEXT_PATTERN.match(cls._normalise_licence_text(candidate))
            if match:
                if not match[1]:
                    return "CC"  # Creative Commons Attribution/Zero ... without SPDX name: a CC licence
                tokens = re.split(r"[ _-]+", match[1].upper())  # CC BY NC SA, CCBY, CC0, CC 0
                if tokens[0] == "CCBY":
                    tokens = ["CC", "BY", *tokens[1:]]
                short = "CC0" if tokens in (["CC0"], ["CC", "0"]) else "-".join(tokens)
                return f"{short}-{match[2]}" if match[2] else short
        return None

    @classmethod
    def is_license_text(cls, value):
        """A rights text which is clearly a licence (SPDX name or id, Creative Commons short form or name)."""
        return isinstance(value, str) and "://" not in value and cls.license_key(value) is not None

    @classmethod
    def is_access_rights_value(cls, value):
        return isinstance(value, str) and bool(cls.ACCESS_RIGHTS_PATTERN.match(value.strip()))

    @classmethod
    def classify_rights(cls, metadict):
        """Move licences found in rights/access level fields to 'license' (licence URLs and rights texts which
        clearly name a licence) and access rights terms found in 'license' to 'access_level' (both fields are
        filled from the same rights elements in many formats). A licence text is not added to 'license' if the
        same licence is there as URL already."""
        if not isinstance(metadict, dict):
            return metadict

        def as_list(value):
            if value in (None, ""):
                return []
            return list(value) if isinstance(value, (list, tuple)) else [value]

        licenses = as_list(metadict.get("license"))
        access_levels = as_list(metadict.get("access_level"))
        if not licenses and not access_levels:
            return metadict
        moved_licenses = [v for v in access_levels if cls.is_license_value(v) or cls.is_license_text(v)]
        moved_access = [v for v in licenses if cls.is_access_rights_value(v)]
        if not moved_licenses and not moved_access:
            return metadict
        new_licenses = [v for v in licenses if v not in moved_access]
        for value in moved_licenses:
            if value in new_licenses:
                continue
            key = cls.license_key(value) if cls.is_license_text(value) else None
            if key and any(cls.license_key(v) == key for v in new_licenses if isinstance(v, str) and "://" in v):
                continue  # the same licence is given as URL already
            new_licenses.append(value)
        new_access = [v for v in access_levels if v not in moved_licenses]
        new_access += [v for v in moved_access if v not in new_access]
        metadict["license"] = new_licenses or None
        metadict["access_level"] = new_access or None
        return metadict

    @staticmethod
    def standard_evidence_of(schema, namespaces, evidence=None):
        """Evidence for metadata standards of one document: [{"uri", "level"}]. Collectors which do not
        distinguish (evidence=None) state the format of the document: schema and namespaces count as root.
        Collectors which do, determine the root evidence themselves (the schema argument is sometimes only
        a default, e.g. schema.org for any JSON-LD)."""
        result, known = [], set()

        def add(uri, level):
            uri = str(uri).strip() if uri is not None else ""
            if uri and uri not in known:
                known.add(uri)
                result.append({"uri": uri, "level": level})

        if evidence is None:
            add(schema, EVIDENCE_ROOT)
            for ns in namespaces:
                add(ns, EVIDENCE_ROOT)
        else:
            for uri, level in evidence:
                add(uri, level)
        return result

    async def merge_metadata(self, metadict, url, method, format, mimetype, schema="", namespaces=None, evidence=None):
        try:
            offering_method = None
            if namespaces is None:
                namespaces = []
            elif not isinstance(namespaces, list):
                namespaces = [namespaces]
            # copy: inserting the schema must neither change the collector's namespace list
            # nor a shared default list (namespaces=[] grew with every call before)
            test_uris = list(namespaces)
            if schema != "":
                test_uris.insert(0, schema)
            metadata_standard = self.metadata_helper.get_metadata_standard_by_uris(test_uris)
            allow_merge = True
            if self.allowed_metadata_standards:
                if metadata_standard in self.allowed_metadata_standards:
                    allow_merge = True
                else:
                    allow_merge = False
                    self.logger.warning(
                        self.ch.get_metric("metadata_properties")
                        + " : Harvesting of this metadata is explicitely disabled in the metric configuration-:"
                        + str(metadata_standard)
                    )
            if isinstance(metadict, dict) and allow_merge is True:
                self.classify_rights(metadict)
                for r in metadict.keys():
                    if r in self.reference_elements or r == "datacite_client":
                        # enforce lists
                        if r in ["keywords", "access_level", "license", "object_type", "publisher"]:
                            if isinstance(metadict[r], str):
                                if r == "keywords":
                                    metadict[r] = metadict[r].split(",")
                                else:
                                    metadict[r] = [metadict[r]]

                        # merging
                        # publisher special case
                        if r == "publisher":
                            if not isinstance(metadict[r], list):
                                metadict[r] = [metadict[r]]
                            newpublisher = []
                            for publisherentry in metadict[r]:
                                if isinstance(publisherentry, str):
                                    pubid_helper = IdentifierHelper(publisherentry)
                                    if pubid_helper.preferred_schema:
                                        publisherentry = {"url": publisherentry}
                                    else:
                                        publisherentry = {"name": publisherentry}

                                newpublisher.append(publisherentry)
                            metadict[r] = newpublisher

                        if r == "object_identifier" and isinstance(self.metadata_merged.get(r), str):
                            self.metadata_merged[r] = [self.metadata_merged[r]]
                        if r == "object_content_identifier" and self.metadata_merged.get(r):
                            self.metadata_merged[r] = self.merge_content_identifiers(
                                self.metadata_merged[r], metadict[r]
                            )
                            continue
                        if self.metadata_merged.get(r):
                            msimilarity = 0
                            if isinstance(self.metadata_merged[r], str) and self.metadata_merged[r] != metadict[r]:
                                # property value similarity
                                msimilarity = fuzz.token_sort_ratio(self.metadata_merged[r], str(metadict[r]))
                                if msimilarity <= 50:
                                    self.logger.info(
                                        self.ch.get_metric("metadata_properties")
                                        + " : Metadata property differs from metadata previously offered in a different formats -: "
                                        + str(r)
                                        + ": "
                                        + str(self.metadata_merged[r])[:50]
                                        + " vs. "
                                        + str(metadict[r])[:50]
                                    )

                            if isinstance(self.metadata_merged[r], list):
                                metaprop = metadict[r]
                                if isinstance(metaprop, list):
                                    self.metadata_merged[r].extend(metaprop)
                                else:
                                    self.metadata_merged[r].append(metaprop)
                                # make list unique
                                unique_merged = []
                                for e in self.metadata_merged[r]:
                                    if e not in unique_merged:
                                        unique_merged.append(e)
                                self.metadata_merged[r] = unique_merged
                            # overwrite old property value in case new one is longer but similar to the old one, otherwise keep the old one
                            elif isinstance(self.metadata_merged[r], str) and isinstance(metadict[r], str):
                                if len(self.metadata_merged[r]) < len(metadict[r]):
                                    if msimilarity > 80:
                                        self.metadata_merged[r] = metadict[r]
                        else:
                            self.metadata_merged[r] = metadict[r]
                if metadict.get("object_identifier"):
                    if not isinstance(metadict.get("object_identifier"), list):
                        metadict["object_identifier"] = [metadict.get("object_identifier")]
                    for object_identifier in metadict.get("object_identifier"):
                        resolves_to_landing_domain = False
                        pid_helper = IdentifierHelper(object_identifier, self.logger)
                        if (
                            pid_helper.identifier_url not in self.pid_collector
                            and pid_helper.is_persistent
                            and pid_helper.preferred_schema in self.valid_pid_types
                        ):
                            pid_record = await pid_helper.get_identifier_info(self.pid_collector, self.resolve_pids)
                            self.pid_collector[pid_helper.identifier_url] = pid_record
                            resolves_to_landing_domain = self.check_if_pid_resolves_to_landing_page(
                                pid_helper.identifier_url
                            )
                            # verified means: it resolves and if a PID isd given in the metadata it shall resolves to an URL which is part of the landing domain
                            self.pid_collector[pid_helper.identifier_url]["verified"] = resolves_to_landing_domain

                if metadict.get("related_resources"):
                    self.related_resources.extend(metadict.get("related_resources"))
                # uniquify

                empty_related = [v for v in self.related_resources if not v.get("related_resource")]
                if empty_related:
                    self.logger.warning(
                        "FsF-I3-01M : Found missing link(s) to related resource(s) -: " + str(empty_related)
                    )
                try:
                    self.related_resources = list(
                        {v["related_resource"]: v for v in self.related_resources if v.get("related_resource")}.values()
                    )
                except Exception as e:
                    self.logger.debug(f"Could not uniquify related resources -: {e}")
                if metadict.get("object_content_identifier"):
                    self.logger.info(
                        "FsF-F3-01M : Found data links in "
                        + str(format)
                        + " metadata -: "
                        + str(len(metadict.get("object_content_identifier")))
                    )
                ## add: mechanism ('content negotiation', 'typed links', 'embedded')
                ## add: format namespace
                if isinstance(method, enum.Enum):
                    if isinstance(method.value, dict):
                        offering_method = method.value.get("method").acronym()
                    method = method.name
                metadict2 = copy.deepcopy(metadict)
                mdict = dict(
                    {
                        "method": method,
                        "offering_method": offering_method,
                        "url": url,
                        "format": format.acronym(),
                        "metadata_standard": metadata_standard,
                        "mime": mimetype,
                        "schema": schema,
                        "metadata": metadict2,
                        "namespaces": namespaces,
                        # evidence for metadata standards (FsF-R1.3-01M), see standard_evidence_of
                        "standard_evidence": self.standard_evidence_of(schema, namespaces, evidence),
                    }
                )

                is_duplicate = mdict in self.metadata_unmerged
                if not is_duplicate:
                    self.metadata_unmerged.append(mdict)
        except Exception as e:
            self.logger.warning(
                f"{self.ch.get_metric('metadata_properties')} : Metadata merge error -: {e} ({format}, {mimetype}, {schema})"
            )

    @staticmethod
    def merge_content_identifiers(merged, new):
        """Data links of several sources, merged by URL: a link already known is completed with the details
        (type, size ...) it lacks, a new link is added."""
        merged = [dict(e) if isinstance(e, dict) else e for e in (merged if isinstance(merged, list) else [merged])]
        by_url = {e.get("url"): e for e in merged if isinstance(e, dict) and e.get("url")}
        for entry in new if isinstance(new, list) else [new]:
            if isinstance(entry, dict) and entry.get("url"):
                known = by_url.get(entry["url"])
                if known is None:
                    entry = dict(entry)
                    merged.append(entry)
                    by_url[entry["url"]] = entry
                else:
                    for key, value in entry.items():
                        if value not in (None, "", []) and known.get(key) in (None, "", []):
                            known[key] = value
            elif entry not in merged:
                merged.append(entry)
        return merged

    def exclude_null(self, dt):
        # identical to MetaDataCollector.exclude_null (each value is cleaned once, not twice per level)
        return MetaDataCollector.exclude_null(self, dt)

    def check_if_pid_resolves_to_landing_page(self, pid_url=None):
        if pid_url in self.pid_collector:
            candidate_landing_url = self.pid_collector[pid_url].get("resolved_url")
            if candidate_landing_url and self.landing_url:
                candidate_landing_url_parts = extract(candidate_landing_url)
                input_id_domain = candidate_landing_url_parts.domain + "." + candidate_landing_url_parts.suffix
                if self.landing_domain != input_id_domain:
                    self.logger.warning(
                        self.ch.get_metric("pid")
                        + " : Landing page domain resolved from PID found in metadata does not match with input URL domain -:"
                        + str(self.landing_domain)
                        + " <> "
                        + str(input_id_domain)
                    )
                    self.logger.warning(
                        self.ch.get_metric("metadata_properties")
                        + " : Landing page domain resolved from PID found in metadata does not match with input URL domain -:"
                        + str(self.landing_domain)
                        + " <> "
                        + str(input_id_domain)
                    )
                    return False
                else:
                    self.logger.info(
                        self.ch.get_metric("pid")
                        + " : Verified PID found in metadata since it is resolving to user input URL domain"
                    )
                    return True
            else:
                return False
        else:
            return False

    def check_pidtest_repeat(self):
        if self.related_resources:
            for relation in self.related_resources:
                try:
                    if relation.get("relation_type") == "isPartOf" and isinstance(
                        relation.get("related_resource"), str
                    ):
                        parent_identifier = IdentifierHelper(relation.get("related_resource"), self.logger)
                        if parent_identifier.is_persistent:
                            self.logger.info(
                                self.ch.get_metric("metadata_properties")
                                + " : Found parent (isPartOf) identifier which is a PID in metadata, you may consider to assess the parent"
                            )
                except Exception as e:
                    self.logger.debug(f"Relation check error -: {e}")
        if self.metadata_merged.get("object_identifier"):
            if isinstance(self.metadata_merged.get("object_identifier"), list):
                identifiertotest = self.metadata_merged.get("object_identifier")
            else:
                identifiertotest = [self.metadata_merged.get("object_identifier")]
            if self.pid_scheme is None:
                found_pids = {}
                for pidcandidate in identifiertotest:
                    idhelper = IdentifierHelper(pidcandidate, self.logger)
                    found_id_scheme = idhelper.preferred_schema
                    validated = False
                    if self.pid_collector.get(idhelper.identifier_url):
                        if self.pid_collector.get(idhelper.identifier_url).get("verified"):
                            validated = True
                    else:
                        validated = False
                    if idhelper.is_persistent and validated:
                        found_pids[found_id_scheme] = idhelper.get_identifier_url()
                if len(found_pids) >= 1 and self.repeat_pid_check is False:
                    self.logger.info(
                        self.ch.get_metric("metadata_properties")
                        + " : Found object identifier in metadata, repeating PID check for "
                        + str(self.ch.get_metric("pid"))
                    )
                    self.logger.info(
                        self.ch.get_metric("pid")
                        + " : Found object identifier in metadata during FsF-F2-01M, therefore PID check was repeated"
                    )
                    self.repeat_pid_check = True
                    if "doi" in found_pids:
                        self.pid_url = found_pids["doi"]
                        self.pid_scheme = "doi"
                    else:
                        self.pid_scheme, self.pid_url = next(iter(found_pids.items()))

    async def get_signposting_object_identifier(self):
        """cite-as PIDs are merged with the other signposting values (merge_typed_links); only reported here."""
        for signposting_pid_link in self.signposting_helper.get_links("cite-as", ["header", "linkset", "content"]):
            signposting_pid = signposting_pid_link.get("url")
            if signposting_pid:
                self.logger.info(
                    self.ch.get_metric("pid")
                    + " : Found object identifier (cite-as) in signposting links -:"
                    + str(signposting_pid)
                )
                if not signposting_pid_link.get("type"):
                    self.logger.warning(
                        self.ch.get_metric("pid")
                        + " : Found cite-as signposting links has no type attribute-:"
                        + str(signposting_pid)
                    )

    def raise_warning_if_javascript_page(self, response_content):
        # check if javascript generated content only:
        ret = False
        try:
            soup = BeautifulSoup(response_content, features="html.parser")
            script_content = soup.find_all("script")
            for script in soup(["script", "style", "title", "noscript"]):
                script.extract()
            text_content = soup.get_text(strip=True)
            if "recaptcha" in str(script_content):
                self.logger.warning(
                    self.ch.get_metric("pid")
                    + " : Landing page seems to be CAPTCHA protected, probably could not detect enough content"
                )
                self.logger.warning(
                    self.ch.get_metric("metadata_properties")
                    + " : Landing page seems to be CAPTCHA protected, probably could not detect enough content"
                )

            meta_refresh = soup.find("meta", attrs={"http-equiv": re.compile(r"refresh", re.I)})
            if meta_refresh:
                content_attr = meta_refresh.get("content", "")
                match = re.search(r"URL=(.+)", content_attr, re.I)
                redirect_url = match.group(1) if match else None
                if redirect_url:
                    self.logger.warning(
                        self.ch.get_metric("pid")
                        + f" : Landing page contains a meta-refresh redirect to {redirect_url}"
                    )
                    self.logger.warning(
                        self.ch.get_metric("metadata_properties")
                        + f" : Landing page contains a meta-refresh redirect to {redirect_url}"
                    )

            if (len(str(script_content)) > len(str(text_content))) and len(text_content) <= 150 and not meta_refresh:
                self.logger.warning(
                    self.ch.get_metric("pid")
                    + " : Landing page seems to be JavaScript generated, could not detect enough content"
                )
                self.logger.warning(
                    self.ch.get_metric("metadata_properties")
                    + " : Landing page seems to be JavaScript generated, could not detect enough content"
                )
                ret = True

        except Exception:
            pass
        return ret

    def clean_html_language_tag(self, response_content):
        # avoid RDFa errors
        try:
            langregex = r"<html\s.*lang\s*=\s*\"([^\"]+)\""
            lm = re.search(langregex, response_content)
            if lm:
                lang = lm[1]
                if not re.match(r"^[a-zA-Z]+(?:-[a-zA-Z0-9]+)*$", lang):
                    self.logger.warning(
                        self.ch.get_metric("pid")
                        + " : Trying to fix invalid language tag detected in HTML -: "
                        + str(lang)
                    )
                    response_content = response_content.replace(lang, "en")
        except Exception:
            pass
        return response_content

    def retrieve_metadata_embedded_extruct(self):
        # extract contents from the landing page using extruct, which returns a dict with
        # keys 'json-ld', 'microdata', 'microformat','opengraph','rdfa'
        syntaxes = ["microdata", "opengraph", "json-ld"]
        extracted = {}

        if self.landing_html:
            try:
                extruct_target = self.landing_html.encode("utf-8")
            except Exception:
                extruct_target = self.landing_html
                pass

            try:
                self.logger.info(
                    "{} : Trying to identify EMBEDDED  Microdata, OpenGraph or Schema.org -: {}".format(
                        self.ch.get_metric("metadata_properties"), self.landing_url
                    )
                )
                # remove html comments which sometimes fails in extruct...
                try:
                    extruct_target = re.sub("(<!--.*?-->)", "", extruct_target.decode("utf-8")).encode("utf-8")
                except Exception:
                    pass

                for syntax in syntaxes:
                    try:
                        self.logger.debug(
                            "%s : Extracting %s metadata from %s",
                            self.ch.get_metric("metadata_properties"),
                            syntax,
                            self.landing_url,
                        )

                        result = extruct.extract(
                            extruct_target,
                            syntaxes=[syntax],
                            encoding="utf-8",
                        )

                        if isinstance(result, dict):
                            for key, value in result.items():
                                if value:
                                    extracted[key] = value

                    except Exception:
                        self.logger.warning(
                            "%s : Failed extracting %s metadata (using extruct) from %s",
                            self.ch.get_metric("metadata_properties"),
                            syntax,
                            self.landing_url,
                        )

            except Exception as e:
                extracted = {}
                self.logger.warning(
                    "{} : Failed to parse HTML embedded Microdata, OpenGraph or Schema.org -: {}".format(
                        self.ch.get_metric("metadata_properties"), self.landing_url + " E:" + str(e)
                    )
                )
            # remove empty items
            if isinstance(extracted, dict):
                extracted = {k: v for k, v in extracted.items() if v}
                if len(extracted) == 0:
                    extracted = {}
        else:
            self.logger.debug(f"{self.ch.get_metric('metadata_properties')} : No landing page HTML for extruct")
        return extracted

    async def download_and_init_content(self):
        requestHelper = None
        try:
            self.logger.info(
                self.ch.get_metric("metadata_properties") + " : Trying to resolve input URL -: " + str(self.id)
            )
            # check if is PID in this case complete to URL and add to pid_collector
            idhelper = IdentifierHelper(self.id, self.logger)
            if idhelper.is_persistent:
                self.pid_scheme = idhelper.preferred_schema
                self.pid_url = idhelper.identifier_url
                self.pid_collector[self.pid_url] = {
                    "pid": self.id,
                    "pid_url": self.pid_url,
                    "scheme": self.pid_scheme,
                    "is_persistent": True,
                }
                # as a input PID it is verified even if it is not resolved
                self.pid_collector[self.pid_url]["verified"] = True

            input_url = idhelper.get_identifier_url()
            # the auth token belongs to the repository: allow it for the input host only if the input
            # is not a PID (doi.org, handle.net etc. must not receive it); the landing host follows below
            if self.auth_token:
                restrict_auth_hosts()
                if not idhelper.is_persistent:
                    allow_auth_host(input_url)

            input_urlscheme = urlparse(input_url).scheme
            if input_urlscheme in self.STANDARD_PROTOCOLS:
                self.origin_url = input_url
                requestHelper = RequestHelper(input_url, self.logger)
                requestHelper.setAuthToken(self.auth_token, self.auth_token_type)
                requestHelper.setAcceptType(AcceptTypes.default)  # request
                # content_negotiate() returns the response, the content is read from requestHelper.response
                await requestHelper.content_negotiate(self.ch.get_metric("pid"), ignore_html=False, check_antibot=True)
                landing_candidate = requestHelper.response.redirect_url
                if self.auth_token and landing_candidate:
                    # the resolved landing page host may receive the token from now on
                    allow_auth_host(landing_candidate)
                    # a PID redirected to a protected landing page: the token was not sent to the
                    # (until then unknown) landing host -> request the landing page again with token
                    if requestHelper.response.status in [401, 403] and not requestHelper.route_log.get("auth_sent"):
                        self.logger.info(
                            self.ch.get_metric("pid")
                            + " : Landing page requires authentication, retrying with auth token -: "
                            + str(landing_candidate)
                        )
                        requestHelper = RequestHelper(landing_candidate, self.logger)
                        requestHelper.setAuthToken(self.auth_token, self.auth_token_type)
                        requestHelper.setAcceptType(AcceptTypes.default)
                        await requestHelper.content_negotiate(
                            self.ch.get_metric("pid"), ignore_html=False, check_antibot=True
                        )
                response = requestHelper.response
                # always add status list!
                if self.pid_url in self.pid_collector:
                    self.pid_collector[self.pid_url]["status_list"] = response.status_list
                self.redirect_url = response.redirect_url
                self.landing_page_status = response.status
                self.landing_page_state = self.classify_landing_response(response)
                await self.init_landing_page(requestHelper, input_url)
            else:
                self.logger.warning(
                    self.ch.get_metric("metadata_properties")
                    + " :Skipping Embedded tests, no scheme/protocol detected to be able to resolve "
                    + (str(self.id))
                )
        except Exception as e:
            self.logger.debug("Landing page retrieval traceback", exc_info=True)
            self.logger.error(self.ch.get_metric("metadata_properties") + " : Resource inaccessible -: E:" + str(e))
        response = getattr(requestHelper, "response", None)
        if response is not None and response.redirect_list:
            self.landing_redirect_list = response.redirect_list
            self.landing_redirect_status_list = response.redirect_status_list

    # PID targets of a PID system for PIDs without a valid target
    INVALID_PID_TARGETS = ["https://datacite.org/invalid.html"]

    def classify_landing_response(self, response):
        """The state of the response to the (resolved) input URL, the only place where status codes are
        interpreted."""
        url = getattr(response, "redirect_url", None)
        status = getattr(response, "status", None)
        if not url or status is None:
            return LandingPageState.ERROR
        if url in self.INVALID_PID_TARGETS:
            return LandingPageState.INVALID_PID
        if status in (200, 203):  # 203: modified by a proxy, still a representation of the resource
            return LandingPageState.ACCESSIBLE
        if status == 202:
            return LandingPageState.NOT_DELIVERED
        if status == 410:
            return LandingPageState.TOMBSTONE
        if status in (401, 402, 403):
            return LandingPageState.AUTH_REQUIRED
        return LandingPageState.ERROR

    def log_landing_page_state(self, response, input_url):
        state = self.landing_page_state
        status = str(getattr(response, "status", None))
        url = str(getattr(response, "redirect_url", None))
        if state is LandingPageState.TOMBSTONE:
            self.logger.warning(
                self.ch.get_metric("pid")
                + " : Resource GONE, potential tombstone page, identifier returned http status code -: "
                + status
            )
        elif state is LandingPageState.NOT_DELIVERED:
            self.logger.warning(
                self.ch.get_metric("pid")
                + " : Landing page not delivered (202 Accepted, possibly an anti-bot challenge) -: "
                + url
            )
        elif state is LandingPageState.AUTH_REQUIRED:
            self.logger.warning(
                self.ch.get_metric("pid")
                + " : Resource inaccessible, identifier returned http status code -: "
                + status
            )
        elif state is LandingPageState.INVALID_PID:
            self.logger.warning(self.ch.get_metric("pid") + " : Invalid DOI, identifier resolved to -: " + url)
        elif state is LandingPageState.ERROR:
            # e.g. "http://dda.dk/catalogue/349 -> https://www.rigsarkivet.dk/, status -: 603 (timeout: timed out)"
            target = str(input_url)
            redirect_url = getattr(response, "redirect_url", None)
            if redirect_url and redirect_url != input_url:
                target += " -> " + str(redirect_url)
            raw_status = getattr(response, "status", None)
            details = [d for d in (status_reason(raw_status), getattr(response, "error", None)) if d]
            self.logger.error(
                self.ch.get_metric("metadata_properties")
                + " : Resource inaccessible, could not resolve input URL -: "
                + target
                + ", status -: "
                + status
                + (" (" + ": ".join(details) + ")" if details else "")
            )

    async def init_landing_page(self, requestHelper, input_url):
        """Set the landing page from the response according to its state: an accessible page and a tombstone
        page (whose metadata and Link header remain readable, FAIR A2) are used, all other responses are not."""
        response = requestHelper.response
        state = self.landing_page_state
        self.log_landing_page_state(response, input_url)
        if state is LandingPageState.INVALID_PID and self.pid_url in self.pid_collector:
            # registered in the PID system (it redirected), but to a placeholder
            self.pid_collector[self.pid_url]["resolved_url"] = response.redirect_url
        if state not in (LandingPageState.ACCESSIBLE, LandingPageState.TOMBSTONE):
            return
        self.landing_url = response.redirect_url
        self.landing_content_type = response.content_type
        self.landing_declared_content_type = response.declared_content_type
        self.landing_detected_content_types = list(response.detected_content_types or [])
        self.landing_content_type_conflict = response.content_type_conflict
        # all Link headers, not only the first one
        self.landing_headers = response.headers_dict
        up = urlparse(self.landing_url)
        upp = extract(self.landing_url)
        self.landing_origin = f"{up.scheme}://{up.netloc}"
        self.landing_domain = upp.domain + "." + upp.suffix
        if "html" in str(response.content_type):
            self.is_html_page = True
            # str, decoded with the charset of the page (rendered HTML is str as well)
            self.landing_html = response.text
        else:
            self.logger.info(
                self.ch.get_metric("metadata_properties")
                + " :Content type is "
                + str(response.content_type)
                + ", therefore skipping Embedded metadata (microdata, RDFa) tests"
            )
        if state is not LandingPageState.ACCESSIBLE:
            return
        self.isLandingPageAccessible = True
        if self.pid_url in self.pid_collector:
            self.pid_collector[self.pid_url]["verified"] = True
            self.pid_collector[self.pid_url]["resolved_url"] = self.landing_url
        if requestHelper.route_log.get("antibot"):
            # only reported: the detection may be wrong, the page is still evaluated
            self.logger.warning(
                self.ch.get_metric("metadata_properties")
                + " : Landing page may be an anti-bot challenge, metadata may be missing -: "
                + str(requestHelper.route_log.get("antibot_provider"))
            )
        # check if page was JS generated, if so use a headless browser and replace the html to investigate
        if self.is_html_page and self.raise_warning_if_javascript_page(response.content) and self.use_headless_browser:
            ## waiting for the headless browser response and its rendered html
            rendered_html = await requestHelper.render_page(metric_id=self.ch.get_metric("metadata_properties"))
            if not rendered_html:
                self.logger.warning(
                    self.ch.get_metric("metadata_properties") + " : Headless browser returned no rendered HTML"
                )
            else:
                render_ratio = round(100 - (len(self.landing_html) / len(rendered_html) * 100), 2)
                if render_ratio > 10:
                    self.logger.warning(
                        self.ch.get_metric("metadata_properties")
                        + " : The HTML code generated by JS accounts for more than -: "
                        + str(render_ratio)
                        + "% "
                    )
                # only replace the downloaded HTML if rendering produced something
                self.landing_html = rendered_html

    async def retrieve_metadata_embedded(self):
        # ======= RETRIEVE METADATA FROM LANDING PAGE =======
        await self.download_and_init_content()
        # signposting (Link header, linkset) and typed links are read first and for every landing page,
        # also for non HTML ones - signposting is defined on the HTTP level
        await self.set_typed_links()

        if self.landing_url and self.is_html_page:
            if (
                self.is_harvesting_method_allowed(MetadataOfferingMethods.RDFA)
                or self.is_harvesting_method_allowed(MetadataOfferingMethods.MICRODATA)
                or self.is_harvesting_method_allowed(MetadataOfferingMethods.META_TAGS)
                or self.is_harvesting_method_allowed(MetadataOfferingMethods.JSON_IN_HTML)
            ):
                self.logger.info(
                    self.ch.get_metric("metadata_properties")
                    + " : Starting to analyse EMBEDDED metadata at -: "
                    + str(self.landing_url)
                )
                # test if content is html otherwise skip embedded tests
                if "html" in str(self.landing_content_type):
                    # ========= retrieve schema.org (embedded, or from via content-negotiation if pid provided) =========
                    extruct_metadata = self.retrieve_metadata_embedded_extruct()
                    # if extruct_metadata:
                    ext_meta = extruct_metadata.get("json-ld")
                    # comment the line below if jmespath handling of embedded json-ld is preferred, otherwise json-ls always will be handles as graph
                    ext_meta = json.dumps(ext_meta)
                    # shallow @id cleaning https://metadata.bgs.ac.uk/geonetwork/srv/api/records/6abc401d-250a-5469-e054-002128a47908 has  "@id":"not available":
                    try:
                        juris = re.findall(r'"@id"\s?:\s?"(.*?)"', ext_meta)
                        for juri in juris:
                            if " " in juri:
                                rjuri = urllib.parse.quote(juri)
                                ext_meta = ext_meta.replace(juri, rjuri)
                    except:
                        pass
                    self.logger.info(
                        self.ch.get_metric("metadata_properties")
                        + " : Trying to retrieve schema.org JSON-LD metadata from html page"
                    )
                    schemaorg_collector_embedded = MetaDataCollectorRdf(
                        loggerinst=self.logger,
                        target_url=(self.pid_url or self.landing_url),
                        json_ld_content=ext_meta,
                        source=MetadataSources.SCHEMAORG_EMBEDDED,
                    )
                    schemaorg_collector_embedded.input_doi = MetaDataCollectorRdf.normalized_doi(self.input_id)
                    source_schemaorg, schemaorg_dict = await schemaorg_collector_embedded.parse_metadata()
                    metaformat = schemaorg_collector_embedded.metadata_format
                    schemaorg_dict = self.exclude_null(schemaorg_dict)
                    if schemaorg_dict:
                        self.namespace_uri.extend(schemaorg_collector_embedded.namespaces)
                        MetaDataCollector.merge_linked_namespaces(
                            self.linked_namespace_uri, schemaorg_collector_embedded.getLinkedNamespaces()
                        )
                        self.add_metadata_source(source_schemaorg)
                        # if schemaorg_dict.get("related_resources"):
                        # add object type for future reference
                        await self.merge_metadata(
                            schemaorg_dict,
                            self.landing_url,
                            source_schemaorg,
                            metaformat,
                            "application/ld+json",
                            "http://schema.org",
                            schemaorg_collector_embedded.namespaces,
                            evidence=schemaorg_collector_embedded.get_standard_evidence(),
                        )
                        self.logger.log(
                            self.LOG_SUCCESS,
                            self.ch.get_metric("metadata_properties")
                            + " : Found embedded (schema.org) JSON-LD metadata in html page -: "
                            + str(schemaorg_dict.keys()),
                        )
                    else:
                        self.logger.info(
                            self.ch.get_metric("metadata_properties")
                            + " : schema.org JSON-LD metadata in html page UNAVAILABLE"
                        )

                    # ========= retrieve dublin core embedded in html page =========
                    await self.extract_embedded_dublin_core(self.landing_html)

                    # ========= retrieve embedded rdfa and microdata metadata ========

                    await self.extract_embedded_rdfa(self.landing_html)
                    await self.extract_embedded_microdata(extruct_metadata)

                    # ========= retrieve highwire and eprints embedded in html page =========

                    await self.extract_embedded_highwire(self.landing_html)

                    # ======== retrieve OpenGraph metadata
                    self.logger.info(
                        self.ch.get_metric("metadata_properties")
                        + " : Trying to retrieve OpenGraph metadata from html page"
                    )

                    ext_meta = extruct_metadata.get("opengraph")
                    opengraph_collector = MetaDataCollectorOpenGraph(
                        loggerinst=self.logger, sourcemetadata=ext_meta, mapping=Mapper.OG_MAPPING
                    )
                    source_opengraph, opengraph_dict = await opengraph_collector.parse_metadata()
                    opengraph_dict = self.exclude_null(opengraph_dict)
                    if opengraph_dict:
                        self.namespace_uri.extend(opengraph_collector.namespaces)
                        self.add_metadata_source(source_opengraph)
                        await self.merge_metadata(
                            opengraph_dict,
                            self.landing_url,
                            source_opengraph,
                            opengraph_collector.metadata_format,
                            "text/html",
                            "https://ogp.me/",
                            opengraph_collector.namespaces,
                        )

                        self.logger.log(
                            self.LOG_SUCCESS,
                            self.ch.get_metric("metadata_properties")
                            + " : Found OpenGraph metadata -: "
                            + str(opengraph_dict.keys()),
                        )
                    else:
                        self.logger.info(
                            self.ch.get_metric("metadata_properties") + " : OpenGraph metadata UNAVAILABLE"
                        )

                else:
                    self.logger.warning(
                        self.ch.get_metric("metadata_properties")
                        + " : Skipped EMBEDDED metadata identification of landing page at -: "
                        + str(self.landing_url)
                        + " expected html content but received: "
                        + str(self.landing_content_type)
                    )
            else:
                self.logger.warning(
                    self.ch.get_metric("metadata_properties")
                    + " :Skipping Embedded tests, since no EMBEDDED method in allowed harvesting methods: "
                    + (str(self.allowed_harvesting_methods))
                )

            ############## end of embedded metadata content harvesting
        else:
            # we do not handle non HTML here since this content is discovered via content negotiation
            self.logger.warning(
                self.ch.get_metric("metadata_properties")
                + " : Skipped EMBEDDED metadata identification, no landing page URL or HTML content could be determined"
            )
        # data and licence links from signposting / typed links only complete the embedded metadata
        await self.merge_typed_links()
        self.check_pidtest_repeat()

    async def set_typed_links(self):
        """Read the signposting links (Link header, linkset) and the typed links of the HTML head."""
        if self.landing_url:
            await self.signposting_helper.set_all_typed_and_signposting_links(
                self.landing_url, self.pid_url, self.landing_html, self.landing_headers
            )

    # values given by the links themselves; source per origin of the link
    TYPED_LINK_ORIGINS = (
        (MetadataSources.SIGNPOSTING_LINKS, MetadataOfferingMethods.SIGNPOSTING, ["header", "linkset"]),
        (MetadataSources.TYPED_LINKS, MetadataOfferingMethods.TYPED_LINKS, ["content"]),
    )

    @staticmethod
    def link_profiles(link, key="profile"):
        """Profile URIs of a typed link (profile attribute, space separated), or its URL (key="url")."""
        value = link.get(key) if isinstance(link, dict) else None
        if not value:
            return []
        return [p for p in (value if isinstance(value, list) else str(value).split()) if p]

    def get_typed_link_values(self, origins):
        """Metadata given by signposting / typed links: cite-as (object identifier), item (data links) and
        license."""
        sp = self.signposting_helper
        values = {
            "object_identifier": [lk.get("url") for lk in sp.get_links("cite-as", origins) if lk.get("url")],
            "object_content_identifier": [
                {"url": lk.get("url"), "type": lk.get("type")} for lk in sp.get_links("item", origins) if lk.get("url")
            ],
            "license": [lk.get("url") for lk in sp.get_links("license", origins) if lk.get("url")],
        }
        return {k: list(dict.fromkeys(v)) if k != "object_content_identifier" else v for k, v in values.items() if v}

    async def merge_typed_links(self):
        """Values of signposting links (Link header, linkset) and typed links (HTML head) are merged like
        any other metadata source (after the embedded metadata, which keep precedence for single values)."""
        if not self.landing_url:
            return
        for source, method, origins in self.TYPED_LINK_ORIGINS:
            if not self.is_harvesting_method_allowed(method):
                self.logger.info(
                    self.ch.get_metric("metadata_properties")
                    + " : Skipped disabled harvesting method -: "
                    + str(source.value.get("label"))
                )
                continue
            links_dict = self.get_typed_link_values(origins)
            # rel="profile" (RFC 6906): the landing page states the profile (standard) it follows
            profiles = [
                p for lk in self.signposting_helper.get_links("profile", origins) for p in self.link_profiles(lk, "url")
            ]
            if not links_dict and not profiles:
                continue
            if links_dict.get("object_content_identifier"):
                self.logger.info(
                    "FsF-F3-01M : Found data links in "
                    + str(source.value.get("label"))
                    + " -: "
                    + str(len(links_dict["object_content_identifier"]))
                )
            if links_dict.get("license"):
                self.logger.info(
                    "FsF-R1.1-01M : Found licence link(s) in "
                    + str(source.value.get("label"))
                    + " (rel=license) -: "
                    + str(links_dict["license"])
                )
            if links_dict:
                self.add_metadata_source(source)
            if profiles:
                self.logger.info(
                    "FsF-R1.3-01M : Found profile link(s) in "
                    + str(source.value.get("label"))
                    + " (rel=profile) -: "
                    + str(profiles)
                )
            schema = "https://signposting.org/" if source is MetadataSources.SIGNPOSTING_LINKS else ""
            await self.merge_metadata(
                links_dict,
                self.landing_url,
                source,
                MetadataFormats.LINKS,
                "application/linkset" if source is MetadataSources.SIGNPOSTING_LINKS else "text/html",
                schema,
                evidence=[(p, EVIDENCE_DECLARED) for p in profiles] + ([(schema, EVIDENCE_ROOT)] if schema else []),
            )
        # ======== OpenSearch links
        for search in self.signposting_helper.get_links("search", "content"):
            if search.get("type") in ["application/opensearchdescription+xml"]:
                self.logger.info(
                    "FsF-R1.3-01M : Found OpenSearch link in HTML head (link rel=search) -: " + str(search["url"])
                )
                self.namespace_uri.append("http://a9.com/-/spec/opensearch/1.1/")

    # ================= EXTERNAL metadata: parallel retrieval, ordered merging =================
    # Every external source is split into a fetch step (network: collector.parse_metadata) and a
    # merge step (merge_metadata, namespaces, logging). All fetch steps run concurrently, the merge
    # steps run one after another in the order of the job list - this is the order of the former
    # sequential implementation, therefore the merged metadata does not depend on response times.

    async def _run_jobs(self, jobs):
        """jobs: list of (fetch, merge); fetch() returns a tuple which is passed to merge(*tuple)."""
        if not jobs:
            return
        semaphore = asyncio.Semaphore(MAX_PARALLEL_METADATA_REQUESTS)

        async def guarded(fetch):
            async with semaphore:
                return await fetch()

        results = await asyncio.gather(*(guarded(fetch) for fetch, _merge in jobs), return_exceptions=True)
        for (_fetch, merge), result in zip(jobs, results, strict=True):
            if isinstance(result, BaseException):
                if not isinstance(result, Exception):  # e.g. CancelledError, KeyboardInterrupt
                    raise result
                # one failing source must not stop the others (sequentially it aborted the whole harvesting)
                self.logger.warning(
                    self.ch.get_metric("metadata_properties") + " : Metadata retrieval failed -: " + repr(result)
                )
                continue
            try:
                await merge(*result)
            except Exception as e:
                self.logger.warning(
                    self.ch.get_metric("metadata_properties") + " : Merging retrieved metadata failed -: " + repr(e)
                )

    # ---------- RDF (content negotiation)

    def _jobs_rdf_negotiated(self, target_url_list):
        if not self.is_harvesting_method_allowed(MetadataOfferingMethods.CONTENT_NEGOTIATION):
            self.logger.info(
                self.ch.get_metric("metadata_properties")
                + " : Skipped disabled harvesting method -: "
                + str(MetadataSources.RDF_NEGOTIATED.value.get("label"))
            )
            return []
        return [(functools.partial(self._fetch_rdf_negotiated, u), self._merge_rdf_negotiated) for u in target_url_list]

    async def _fetch_rdf_negotiated(self, targeturl):
        source = MetadataSources.RDF_NEGOTIATED
        self.logger.info(
            self.ch.get_metric("metadata_properties")
            + " : Trying to retrieve RDF metadata through content negotiation from URL -: "
            + str(targeturl)
        )
        neg_rdf_collector = MetaDataCollectorRdf(loggerinst=self.logger, target_url=targeturl, source=source)
        neg_rdf_collector.input_doi = MetaDataCollectorRdf.normalized_doi(self.input_id)
        # the target may be the PID resolver: share_auth_token() restricts the token to the repository hosts
        self.share_auth_token(neg_rdf_collector)
        # the origin URL is a target of its own (unless excluded on purpose, e.g. a DOI with use_datacite=False)
        source_rdf, rdf_dict = await neg_rdf_collector.parse_metadata()
        return targeturl, neg_rdf_collector, source_rdf, rdf_dict

    async def _merge_rdf_negotiated(self, targeturl, neg_rdf_collector, source_rdf, rdf_dict):
        self.namespace_uri.extend(neg_rdf_collector.getNamespaces())
        MetaDataCollector.merge_linked_namespaces(self.linked_namespace_uri, neg_rdf_collector.getLinkedNamespaces())
        rdf_dict = self.exclude_null(rdf_dict)
        if rdf_dict:
            self.logger.log(
                self.LOG_SUCCESS,
                self.ch.get_metric("metadata_properties") + " : Found Linked Data metadata -: " + str(rdf_dict.keys()),
            )
            self.add_metadata_source(source_rdf)
            await self.merge_metadata(
                rdf_dict,
                targeturl,
                source_rdf,
                neg_rdf_collector.metadata_format,
                neg_rdf_collector.getContentType(),
                neg_rdf_collector.main_entity_format,
                neg_rdf_collector.getNamespaces(),
                evidence=neg_rdf_collector.get_standard_evidence(),
            )
        else:
            self.logger.info(self.ch.get_metric("metadata_properties") + " : Linked Data metadata UNAVAILABLE")

    async def retrieve_metadata_external_rdf_negotiated(self, target_url_list=()):
        # ========= retrieve rdf metadata namespaces by content negotiation ========
        await self._run_jobs(self._jobs_rdf_negotiated(target_url_list))

    # ---------- schema.org JSON-LD (content negotiation)

    def _jobs_schemaorg_negotiated(self, target_url_list):
        if not self.is_harvesting_method_allowed(MetadataOfferingMethods.CONTENT_NEGOTIATION):
            self.logger.info(
                self.ch.get_metric("metadata_properties")
                + " : Skipped disabled harvesting method -: "
                + str(MetadataSources.SCHEMAORG_NEGOTIATED.value.get("label"))
            )
            return []
        return [
            (functools.partial(self._fetch_schemaorg_negotiated, u), self._merge_schemaorg_negotiated)
            for u in target_url_list
        ]

    async def _fetch_schemaorg_negotiated(self, target_url):
        self.logger.info(
            self.ch.get_metric("metadata_properties")
            + " : Trying to retrieve schema.org JSON-LD metadata through content negotiation from URL -: "
            + str(target_url)
        )
        schemaorg_collector_negotiated = MetaDataCollectorRdf(
            loggerinst=self.logger, target_url=target_url, source=MetadataSources.SCHEMAORG_NEGOTIATED
        )
        schemaorg_collector_negotiated.input_doi = MetaDataCollectorRdf.normalized_doi(self.input_id)
        schemaorg_collector_negotiated.setAcceptType(AcceptTypes.jsonld)
        self.share_auth_token(schemaorg_collector_negotiated)
        source_schemaorg, schemaorg_dict = await schemaorg_collector_negotiated.parse_metadata()
        return target_url, schemaorg_collector_negotiated, source_schemaorg, schemaorg_dict

    async def _merge_schemaorg_negotiated(
        self, target_url, schemaorg_collector_negotiated, source_schemaorg, schemaorg_dict
    ):
        schemaorg_dict = self.exclude_null(schemaorg_dict)
        if schemaorg_dict:
            self.namespace_uri.extend(schemaorg_collector_negotiated.namespaces)
            MetaDataCollector.merge_linked_namespaces(
                self.linked_namespace_uri, schemaorg_collector_negotiated.getLinkedNamespaces()
            )
            self.add_metadata_source(source_schemaorg)
            await self.merge_metadata(
                schemaorg_dict,
                target_url,
                source_schemaorg,
                schemaorg_collector_negotiated.metadata_format,
                "application/ld+json",
                "http://www.schema.org",
                schemaorg_collector_negotiated.namespaces,
                evidence=schemaorg_collector_negotiated.get_standard_evidence(),
            )
            self.logger.log(
                self.LOG_SUCCESS,
                self.ch.get_metric("metadata_properties")
                + " : Found Schema.org metadata through content negotiation-: "
                + str(schemaorg_dict.keys()),
            )
        else:
            self.logger.info(
                self.ch.get_metric("metadata_properties")
                + " : Schema.org metadata through content negotiation UNAVAILABLE"
            )

    async def retrieve_metadata_external_schemaorg_negotiated(self, target_url_list=()):
        await self._run_jobs(self._jobs_schemaorg_negotiated(target_url_list))

    # ---------- generic XML (content negotiation)

    def _jobs_xml_negotiated(self, target_url_list):
        if not self.is_harvesting_method_allowed(MetadataOfferingMethods.CONTENT_NEGOTIATION):
            self.logger.info(
                self.ch.get_metric("metadata_properties")
                + " : Skipped disabled harvesting method -: "
                + str(MetadataSources.XML_NEGOTIATED.value.get("label"))
            )
            return []
        return [(functools.partial(self._fetch_xml_negotiated, u), self._merge_xml_negotiated) for u in target_url_list]

    async def _fetch_xml_negotiated(self, target_url):
        self.logger.info(
            self.ch.get_metric("metadata_properties")
            + " : Trying to retrieve XML metadata through content negotiation from URL -: "
            + str(target_url)
        )
        negotiated_xml_collector = MetaDataCollectorXML(
            loggerinst=self.logger,
            target_url=target_url,
            link_type=MetadataOfferingMethods.CONTENT_NEGOTIATION,
        )
        self.share_auth_token(negotiated_xml_collector)
        source_neg_xml, metadata_neg_dict = await negotiated_xml_collector.parse_metadata()
        return target_url, negotiated_xml_collector, source_neg_xml, metadata_neg_dict

    async def _merge_xml_negotiated(self, target_url, negotiated_xml_collector, source_neg_xml, metadata_neg_dict):
        neg_namespace = "unknown xml"
        metadata_neg_dict = self.exclude_null(metadata_neg_dict)
        namespaces = negotiated_xml_collector.getNamespaces()
        if namespaces:
            self.namespace_uri.extend(namespaces)
            neg_namespace = namespaces[0]
        MetaDataCollector.merge_linked_namespaces(
            self.linked_namespace_uri, negotiated_xml_collector.getLinkedNamespaces()
        )
        # also XML without recognized data is recorded (its namespaces identify the metadata standard)
        if metadata_neg_dict or namespaces:
            if metadata_neg_dict:
                self.add_metadata_source(source_neg_xml)
            # the URL actually requested (the PID or the landing page), not always the landing page
            await self.merge_metadata(
                metadata_neg_dict or {},
                target_url,
                source_neg_xml,
                negotiated_xml_collector.metadata_format,
                negotiated_xml_collector.getContentType(),
                neg_namespace,
                namespaces,
                evidence=negotiated_xml_collector.get_standard_evidence(),
            )
            if metadata_neg_dict:
                self.logger.log(
                    self.LOG_SUCCESS,
                    self.ch.get_metric("metadata_properties")
                    + " : Found XML metadata through content negotiation-: "
                    + str(metadata_neg_dict.keys()),
                )

    async def retrieve_metadata_external_xml_negotiated(self, target_url_list=()):
        await self._run_jobs(self._jobs_xml_negotiated(target_url_list))

    # ---------- OAI ORE (typed links)

    def _jobs_oai_ore(self):
        jobs = []
        # get_links() returns a list of links
        for oai_link in self.signposting_helper.get_links("resourcemap", ["content", "header"]) or []:
            if oai_link.get("type") in ["application/atom+xml"]:
                self.logger.info(
                    self.ch.get_metric("metadata_properties")
                    + " : Found e.g. Typed Links in HTML Header linking to OAI ORE (atom) Metadata -: ("
                    + str(oai_link["type"] + ")")
                )
                jobs.append((functools.partial(self._fetch_oai_ore, oai_link), self._merge_oai_ore))
        return jobs

    async def _fetch_oai_ore(self, oai_link):
        ore_atom_collector = MetaDataCollectorOreAtom(loggerinst=self.logger, target_url=oai_link["url"])
        self.share_auth_token(ore_atom_collector)
        source_ore, ore_dict = await ore_atom_collector.parse_metadata()
        return oai_link, ore_atom_collector, source_ore, ore_dict

    async def _merge_oai_ore(self, oai_link, ore_atom_collector, source_ore, ore_dict):
        ore_dict = self.exclude_null(ore_dict)
        if ore_dict:
            self.logger.log(
                self.LOG_SUCCESS,
                self.ch.get_metric("metadata_properties") + " : Found OAI ORE metadata -: " + str(ore_dict.keys()),
            )
            self.add_metadata_source(source_ore)
            # argument order: metadict, url, method, format, mimetype, schema, namespaces
            await self.merge_metadata(
                ore_dict,
                oai_link["url"],
                source_ore,
                ore_atom_collector.metadata_format,
                ore_atom_collector.getContentType(),
                "http://www.openarchives.org/ore/terms",
                ore_atom_collector.getNamespaces(),
            )

    # ---------- DataCite JSON (content negotiation)

    def _jobs_datacite(self):
        if not self.is_harvesting_method_allowed(MetadataOfferingMethods.CONTENT_NEGOTIATION):
            self.logger.info(
                self.ch.get_metric("metadata_properties")
                + " : Skipped disabled harvesting method -: "
                + str(MetadataSources.DATACITE_JSON_NEGOTIATED.value.get("label"))
            )
            return []
        # in case use_datacite id false use the landing page URL for content negotiation, otherwise the pid url
        if self.use_datacite is True and self.pid_url:
            datacite_target_url = self.pid_url
        else:
            datacite_target_url = self.landing_url
        if not datacite_target_url:
            self.logger.info(
                self.ch.get_metric("metadata_properties")
                + " : No target URL (PID or landing page) given, therefore Datacite metadata (json) not requested."
            )
            return []
        return [(functools.partial(self._fetch_datacite, datacite_target_url), self._merge_datacite)]

    async def _fetch_datacite(self, datacite_target_url):
        dcite_collector = MetaDataCollectorDatacite(
            mapping=Mapper.DATACITE_JSON_MAPPING, loggerinst=self.logger, pid_url=datacite_target_url
        )
        self.share_auth_token(dcite_collector)
        source_dcitejsn, dcitejsn_dict = await dcite_collector.parse_metadata()
        return datacite_target_url, dcite_collector, source_dcitejsn, dcitejsn_dict

    async def _merge_datacite(self, datacite_target_url, dcite_collector, source_dcitejsn, dcitejsn_dict):
        dcitejsn_dict = self.exclude_null(dcitejsn_dict)
        if dcitejsn_dict:
            self.add_metadata_source(source_dcitejsn)
            self.logger.log(
                self.LOG_SUCCESS,
                self.ch.get_metric("metadata_properties")
                + " : Found Datacite metadata -: "
                + str(dcitejsn_dict.keys()),
            )
            self.namespace_uri.extend(dcite_collector.getNamespaces())
            await self.merge_metadata(
                dcitejsn_dict,
                datacite_target_url,
                source_dcitejsn,
                dcite_collector.metadata_format,
                dcite_collector.getContentType(),
                "http://datacite.org/schema",
                dcite_collector.getNamespaces(),
            )
        else:
            self.logger.info(self.ch.get_metric("metadata_properties") + " : Datacite metadata UNAVAILABLE")

    async def retrieve_metadata_external_datacite(self):
        await self._run_jobs(self._jobs_datacite())

    # ---------- CSL-JSON (content negotiation; doi.org answers for DataCite, Crossref, mEDRA, JaLC, KISTI DOIs)

    def _jobs_csl(self):
        if not self.is_harvesting_method_allowed(MetadataOfferingMethods.CONTENT_NEGOTIATION):
            self.logger.info(
                self.ch.get_metric("metadata_properties")
                + " : Skipped disabled harvesting method -: "
                + str(MetadataSources.CSL_JSON_NEGOTIATED.value.get("label"))
            )
            return []
        # the same target as for DataCite JSON: the PID URL (DOI resolver) if allowed, else the landing page
        if self.use_datacite is True and self.pid_url:
            csl_target_url = self.pid_url
        else:
            csl_target_url = self.landing_url
        if not csl_target_url:
            return []
        return [(functools.partial(self._fetch_csl, csl_target_url), self._merge_csl)]

    async def _fetch_csl(self, csl_target_url):
        csl_collector = MetaDataCollectorCSL(
            mapping=Mapper.CSL_JSON_MAPPING, loggerinst=self.logger, pid_url=csl_target_url
        )
        self.share_auth_token(csl_collector)
        source_csl, csl_dict = await csl_collector.parse_metadata()
        return csl_target_url, csl_collector, source_csl, csl_dict

    async def _merge_csl(self, csl_target_url, csl_collector, source_csl, csl_dict):
        csl_dict = self.exclude_null(csl_dict)
        if csl_dict:
            self.add_metadata_source(source_csl)
            self.logger.log(
                self.LOG_SUCCESS,
                self.ch.get_metric("metadata_properties") + " : Found CSL-JSON metadata -: " + str(csl_dict.keys()),
            )
            self.namespace_uri.extend(csl_collector.getNamespaces())
            await self.merge_metadata(
                csl_dict,
                csl_target_url,
                source_csl,
                csl_collector.metadata_format,
                csl_collector.getContentType(),
                "https://citationstyles.org/",
                csl_collector.getNamespaces(),
            )
        else:
            self.logger.info(self.ch.get_metric("metadata_properties") + " : CSL-JSON metadata UNAVAILABLE")

    def get_connected_metadata_links(self):
        connected_metadata_links = []
        # get all links which lead to metadata are given by signposting, typed links, guessing or in html href
        if self.is_harvesting_method_allowed(MetadataOfferingMethods.SIGNPOSTING) or self.is_harvesting_method_allowed(
            MetadataOfferingMethods.TYPED_LINKS
        ):
            signposting_header_links = []
            # signposting html links
            signposting_html_links = self.signposting_helper.get_links(
                "describedby", "content"
            )  # self.get_html_typed_links(["describedby"])
            # signposting header links
            if self.is_harvesting_method_allowed(MetadataOfferingMethods.SIGNPOSTING):
                signposting_header_links = self.signposting_helper.get_links(
                    "describedby", ["header", "linkset"], False
                )
                if signposting_header_links:
                    self.logger.info(
                        self.ch.get_metric("metadata_properties")
                        + " : Found metadata link as (describedby) signposting header links -:"
                        + str([sl.get("url") for sl in signposting_header_links])
                    )
                if signposting_header_links:
                    connected_metadata_links.extend(signposting_header_links)
            if signposting_html_links:
                connected_metadata_links.extend(signposting_html_links)
            # if signposting_typeset_links:
            if self.is_harvesting_method_allowed(MetadataOfferingMethods.TYPED_LINKS):
                # typed links in the HTML head and in the HTTP Link header (e.g. rel="alternate" to JSON-LD)
                html_typed_links = self.signposting_helper.get_links(
                    ["meta", "alternate meta", "metadata", "alternate"], ["content", "header"], False
                )
                if html_typed_links:
                    connected_metadata_links.extend(html_typed_links)
        return connected_metadata_links

    # ---------- typed / signposting links to RDF or XML metadata

    def _jobs_linked_metadata(self):
        # follow all links identified as typed links, signposting links and get xml or rdf metadata from there
        jobs = []
        typed_metadata_links = self.get_connected_metadata_links()
        if not typed_metadata_links:
            return jobs
        # unique entries for typed links (keeping the order, a set made the order random)
        unique_links = {}
        for link in typed_metadata_links:
            try:
                unique_links.setdefault(tuple(link.items()), link)
            except TypeError:  # unhashable values
                unique_links.setdefault(repr(link), link)
        typed_metadata_links = self.sort_link_list([dict(link) for link in unique_links.values()])
        link_methods_allowed = self.is_harvesting_method_allowed(
            MetadataOfferingMethods.TYPED_LINKS
        ) or self.is_harvesting_method_allowed(MetadataOfferingMethods.SIGNPOSTING)
        for metadata_link in typed_metadata_links:
            if not metadata_link.get("type"):
                # guess type based on e.g. file suffix
                try:
                    metadata_link["type"] = mimetypes.guess_type(metadata_link["url"])[0]
                except Exception:
                    pass
            if re.search(r"[\/+](rdf(\+xml)?|(?:x-)?turtle|ttl|n3|n-triples|ld\+json)+$", str(metadata_link["type"])):
                if link_methods_allowed:
                    self.logger.info(
                        self.ch.get_metric("metadata_properties")
                        + " : Found e.g. Typed Links in HTML Header linking to RDF Metadata -: ("
                        + str(metadata_link["type"])
                        + " "
                        + str(metadata_link["url"])
                        + ")"
                    )
                    jobs.append((functools.partial(self._fetch_linked_rdf, metadata_link), self._merge_linked_rdf))
                else:
                    self.logger.info(
                        self.ch.get_metric("metadata_properties")
                        + " : Skipped disabled harvesting method -: "
                        + str(MetadataSources.RDF_TYPED_LINKS.value.get("label"))
                    )
            elif re.search(r"[+\/]xml$", str(metadata_link["type"])):
                if link_methods_allowed:
                    self.logger.info(
                        self.ch.get_metric("metadata_properties")
                        + " : Found e.g. Typed Links in HTML Header linking to XML Metadata -: ("
                        + str(metadata_link["type"] + " " + metadata_link["url"] + ")")
                    )
                    jobs.append((functools.partial(self._fetch_linked_xml, metadata_link), self._merge_linked_xml))
                else:
                    self.logger.info(
                        self.ch.get_metric("metadata_properties")
                        + " : Skipped disabled harvesting method -: "
                        + str(MetadataSources.XML_TYPED_LINKS.value.get("label"))
                    )
            else:
                self.logger.info(
                    self.ch.get_metric("metadata_properties")
                    + " : Found typed link or signposting link but will ignore (can't handle) mime type -:"
                    + str(metadata_link["type"])
                )
        return jobs

    async def _fetch_linked_rdf(self, metadata_link, response=None):
        """response: the document retrieved already (by the XML collector), parsed instead of requesting it again"""
        if metadata_link.get("source") == MetadataOfferingMethods.SIGNPOSTING.name:
            source = MetadataSources.RDF_SIGNPOSTING_LINKS
        else:
            source = MetadataSources.RDF_TYPED_LINKS
        typed_rdf_collector = MetaDataCollectorRdf(
            loggerinst=self.logger,
            target_url=metadata_link["url"],
            source=source,
            pref_mime_type=metadata_link["type"],
            response=response,
        )
        typed_rdf_collector.input_doi = MetaDataCollectorRdf.normalized_doi(self.input_id)
        # the profile attribute of the link declares the standard of the linked document
        typed_rdf_collector.add_standard_evidence(self.link_profiles(metadata_link), EVIDENCE_DECLARED)
        self.share_auth_token(typed_rdf_collector)
        source_rdf, rdf_dict = await typed_rdf_collector.parse_metadata()
        return metadata_link, typed_rdf_collector, source_rdf, rdf_dict

    async def _merge_linked_rdf(self, metadata_link, typed_rdf_collector, source_rdf, rdf_dict):
        self.namespace_uri.extend(typed_rdf_collector.getNamespaces())
        MetaDataCollector.merge_linked_namespaces(self.linked_namespace_uri, typed_rdf_collector.getLinkedNamespaces())
        rdf_dict = self.exclude_null(rdf_dict)
        if rdf_dict:
            self.logger.log(
                self.LOG_SUCCESS,
                self.ch.get_metric("metadata_properties")
                + " : Found Linked Data (RDF) metadata -: "
                + str(rdf_dict.keys()),
            )
            self.add_metadata_source(source_rdf)
            await self.merge_metadata(
                rdf_dict,
                metadata_link["url"],
                source_rdf,
                typed_rdf_collector.metadata_format,
                typed_rdf_collector.getContentType(),
                typed_rdf_collector.main_entity_format,
                typed_rdf_collector.getNamespaces(),
                evidence=typed_rdf_collector.get_standard_evidence(),
            )
        else:
            self.logger.info(self.ch.get_metric("metadata_properties") + " : Linked Data metadata UNAVAILABLE")

    async def _fetch_linked_xml(self, metadata_link):
        # MetaDataCollectorXML compares link_type with MetadataOfferingMethods members,
        # the link only carries the member name (e.g. "SIGNPOSTING")
        link_type = MetadataOfferingMethods.__members__.get(
            str(metadata_link.get("source")), MetadataOfferingMethods.TYPED_LINKS
        )
        linked_xml_collector = MetaDataCollectorXML(
            loggerinst=self.logger,
            target_url=metadata_link["url"],
            link_type=link_type,
            pref_mime_type=metadata_link.get("type"),
        )
        linked_xml_collector.add_standard_evidence(self.link_profiles(metadata_link), EVIDENCE_DECLARED)
        self.share_auth_token(linked_xml_collector)
        source_linked_xml, linked_xml_dict = await linked_xml_collector.parse_metadata()
        rdf_result = None
        if linked_xml_collector.is_rdf_xml and linked_xml_collector.response is not None:
            # the link announced (generic) XML, but the document is RDF/XML: parse the retrieved document as
            # Linked Data (only for typed / signposting links - content negotiation requests RDF itself)
            self.logger.info(
                self.ch.get_metric("metadata_properties")
                + " : Typed link announced XML, but the linked document is RDF/XML, parsing it as Linked Data -: "
                + str(metadata_link["url"])
            )
            rdf_result = await self._fetch_linked_rdf(metadata_link, response=linked_xml_collector.response)
        return metadata_link, linked_xml_collector, source_linked_xml, linked_xml_dict, rdf_result

    async def _merge_linked_xml(
        self, metadata_link, linked_xml_collector, source_linked_xml, linked_xml_dict, rdf_result=None
    ):
        if rdf_result is not None:
            await self._merge_linked_rdf(*rdf_result)
            return
        lkd_namespace = "unknown xml"
        if not linked_xml_collector.is_xml:
            return
        if len(linked_xml_collector.getNamespaces()) > 0:
            lkd_namespace = linked_xml_collector.getNamespaces()[0]
            self.namespace_uri.extend(linked_xml_collector.getNamespaces())
        MetaDataCollector.merge_linked_namespaces(self.linked_namespace_uri, linked_xml_collector.getLinkedNamespaces())
        if linked_xml_dict:
            if metadata_link.get("source") == MetadataOfferingMethods.SIGNPOSTING.name:
                source_linked_xml = MetadataSources.XML_SIGNPOSTING_LINKS
            else:
                source_linked_xml = MetadataSources.XML_TYPED_LINKS
            self.add_metadata_source(source_linked_xml)
            await self.merge_metadata(
                linked_xml_dict,
                metadata_link["url"],
                source_linked_xml,
                linked_xml_collector.metadata_format,
                linked_xml_collector.getContentType(),
                lkd_namespace,
                linked_xml_collector.getNamespaces(),
                evidence=linked_xml_collector.get_standard_evidence(),
            )
            self.logger.log(
                self.LOG_SUCCESS,
                self.ch.get_metric("metadata_properties")
                + " : Found XML metadata through typed links-: "
                + str(linked_xml_dict.keys()),
            )
        # also add found xml namespaces without recognized data
        elif len(linked_xml_collector.getNamespaces()) > 0:
            await self.merge_metadata(
                dict(),
                metadata_link["url"],
                source_linked_xml,
                linked_xml_collector.metadata_format,
                linked_xml_collector.getContentType(),
                lkd_namespace,
                linked_xml_collector.getNamespaces(),
                evidence=linked_xml_collector.get_standard_evidence(),
            )

    async def retrieve_metadata_external(self, target_url=None, repeat_mode=False):
        if (
            self.is_harvesting_method_allowed(MetadataOfferingMethods.CONTENT_NEGOTIATION)
            or self.is_harvesting_method_allowed(MetadataOfferingMethods.TYPED_LINKS)
            or self.is_harvesting_method_allowed(MetadataOfferingMethods.SIGNPOSTING)
        ):
            self.logger.info(
                self.ch.get_metric("metadata_properties")
                + " : Starting to identify EXTERNAL metadata through content negotiation or typed (signposting) links"
            )
            if self.landing_url or self.pid_url:
                if not self.landing_url:
                    self.logger.warning(
                        self.ch.get_metric("metadata_properties")
                        + " : Landing page could not be identified, therefore EXTERNAL metadata is based on PID only and may be incomplete"
                    )
                target_url_list = [self.origin_url, self.pid_url, self.landing_url]
                if self.use_datacite is False and "doi" == self.pid_scheme:
                    if self.origin_url == self.pid_url:
                        target_url_list = [self.landing_url]
                    else:
                        target_url_list = [self.origin_url, self.landing_url]
                # specific target url
                if isinstance(target_url, str):
                    if self.use_datacite is False and "doi" == self.pid_scheme:
                        target_url_list = []
                    else:
                        target_url_list = [target_url]
                if target_url_list:
                    # unique, without fragment, in a fixed order (a set gave a random order per process)
                    target_url_list = list(dict.fromkeys(tu.split("#")[0] for tu in target_url_list if tu is not None))
                    # same order as the former sequential calls - merging happens in this order
                    jobs = (
                        self._jobs_xml_negotiated(target_url_list)
                        + self._jobs_schemaorg_negotiated(target_url_list)
                        + self._jobs_rdf_negotiated(target_url_list)
                        + self._jobs_datacite()
                        + self._jobs_csl()
                    )
                    if not repeat_mode:
                        jobs += self._jobs_linked_metadata() + self._jobs_oai_ore()
                    await self._run_jobs(jobs)
            else:
                self.logger.warning(
                    self.ch.get_metric("metadata_properties")
                    + " : Skipped EXTERNAL metadata identification, neither a PID nor a landing page URL could be determined"
                )

            # Now if an identifier has been detected in the metadata, potentially check for persistent identifier has to be repeated..
            self.check_pidtest_repeat()
        else:
            self.logger.warning(
                self.ch.get_metric("metadata_properties")
                + " : Skipped EXTERNAL metadata identification, content negotiation, typed links and signposting are disabled"
            )

    def sort_link_list(self, linklist):
        # prefer links entries from dict which look like the landing page url, actually have an url
        # this happens by sorting
        preferred_links = []
        other_links = []
        for link in linklist:
            if self.landing_url and self.landing_url in str(link.get("url")):
                preferred_links.append(link)
            else:
                other_links.append(link)
        return preferred_links + other_links

    ##################### embedded metadata extractors from html

    async def extract_embedded_dublin_core(self, html):
        self.logger.info(
            self.ch.get_metric("metadata_properties") + " : Trying to retrieve Dublin Core metadata from html page"
        )
        dc_collector = MetaDataCollectorDublinCore(
            loggerinst=self.logger, sourcemetadata=html, mapping=Mapper.DC_MAPPING
        )
        source_dc, dc_dict = dc_collector.parse_metadata()
        dc_dict = self.exclude_null(dc_dict)
        if dc_dict:
            self.namespace_uri.extend(dc_collector.namespaces)
            self.add_metadata_source(source_dc)
            await self.merge_metadata(
                dc_dict,
                self.landing_url,
                source_dc,
                dc_collector.metadata_format,
                "text/html",
                "http://purl.org/dc/elements/1.1/",
                dc_collector.namespaces,
            )

            self.logger.log(
                self.LOG_SUCCESS,
                self.ch.get_metric("metadata_properties") + " : Found DublinCore metadata -: " + str(dc_dict.keys()),
            )
        else:
            self.logger.info(self.ch.get_metric("metadata_properties") + " : DublinCore metadata UNAVAILABLE")

    async def extract_embedded_highwire(self, html):
        self.logger.info(
            self.ch.get_metric("metadata_properties")
            + " : Trying to retrieve Highwire and eprints metadata from html page"
        )
        hw_collector = MetaDataCollectorHighwireEprints(loggerinst=self.logger, sourcemetadata=html)
        source_hw, hw_dict = hw_collector.parse_metadata()
        hw_metaformat = hw_collector.metadata_format
        hw_dict = self.exclude_null(hw_dict)
        if hw_dict:
            self.namespace_uri.extend(hw_collector.namespaces)
            self.add_metadata_source(source_hw)
            # if hw_dict.get("related_resources"):
            await self.merge_metadata(
                hw_dict,
                self.landing_url,
                source_hw,
                hw_metaformat,
                "text/html",
                "highwire_eprints",
                hw_collector.namespaces,
            )

            self.logger.log(
                self.LOG_SUCCESS,
                self.ch.get_metric("metadata_properties")
                + " : Found Highwire or eprints metadata -: "
                + str(hw_dict.keys()),
            )
        else:
            self.logger.info(self.ch.get_metric("metadata_properties") + " : Highwire or eprints metadata UNAVAILABLE")

    async def extract_embedded_microdata(self, extruct_metadata):
        self.logger.info(
            self.ch.get_metric("metadata_properties") + " : Trying to retrieve Microdata metadata from html page"
        )

        micro_meta = extruct_metadata.get("microdata")
        microdata_collector = MetaDataCollectorMicroData(
            loggerinst=self.logger, sourcemetadata=micro_meta, mapping=Mapper.MICRODATA_MAPPING
        )
        source_micro, micro_dict = microdata_collector.parse_metadata()
        if micro_dict:
            self.add_metadata_source(source_micro)
            self.namespace_uri.extend(microdata_collector.getNamespaces())
            micro_dict = self.exclude_null(micro_dict)
            await self.merge_metadata(
                micro_dict,
                self.landing_url,
                source_micro,
                microdata_collector.metadata_format,
                "text/html",
                "http://www.w3.org/TR/microdata",
                microdata_collector.getNamespaces(),
            )
            self.logger.log(
                self.LOG_SUCCESS,
                self.ch.get_metric("metadata_properties") + " : Found microdata metadata -: " + str(micro_dict.keys()),
            )

    async def extract_embedded_rdfa(self, html):
        # ================== RDFa
        self.logger.info(
            self.ch.get_metric("metadata_properties") + " : Trying to retrieve RDFa metadata from html page"
        )
        try:
            rdfa_html = html.decode("utf-8")
        except (AttributeError, UnicodeDecodeError):
            rdfa_html = html
        try:
            rdfa_html = self.clean_html_language_tag(rdfa_html)
            rdfabuffer = io.StringIO(rdfa_html)
            rdfa_graph = pyRdfa(media_type="text/html").graph_from_source(rdfabuffer)

            image_suffix = (".jpg", ".jpeg", ".png", ".tif", ".gif", ".svg")

            clean_rdfa_graph = rdflib.Graph()

            for s, p, o in rdfa_graph:
                p_str = str(p).lower()
                s_str = str(s).lower()
                if (
                    "powder-s#describedby" not in p_str
                    and "xhtml/vocab#role" not in p_str
                    and "image" not in p_str
                    and "xhtml/vocab#license" not in p_str
                    and "http://ogp.me/ns" not in p_str
                    and not any(suffix in s_str for suffix in image_suffix)
                ):
                    clean_rdfa_graph.add((s, p, o))
            if len(rdfa_graph) > len(clean_rdfa_graph):
                self.logger.info(
                    self.ch.get_metric("metadata_properties")
                    + " : Detected some RDFa initial context terms (describedby, role, image) but ignored them"
                )

            rdfa_collector = MetaDataCollectorRdf(
                loggerinst=self.logger, target_url=self.landing_url, source=MetadataSources.RDFA_EMBEDDED
            )
            rdfa_collector.input_doi = MetaDataCollectorRdf.normalized_doi(self.input_id)
            self.share_auth_token(rdfa_collector)

            # remote DCAT distributions are retrieved asynchronously before the (sync) graph evaluation
            await rdfa_collector.retrieve_remote_dcat_distributions(clean_rdfa_graph)
            rdfa_dict = rdfa_collector.get_metadata_from_graph(clean_rdfa_graph)

            if rdfa_dict:
                self.add_metadata_source(MetadataSources.RDFA_EMBEDDED)

                self.namespace_uri.extend(rdfa_collector.getNamespaces())
                MetaDataCollector.merge_linked_namespaces(
                    self.linked_namespace_uri, rdfa_collector.getLinkedNamespaces()
                )

                rdfa_dict = self.exclude_null(rdfa_dict)

                await self.merge_metadata(
                    rdfa_dict,
                    self.landing_url,
                    MetadataSources.RDFA_EMBEDDED,
                    rdfa_collector.metadata_format,
                    rdfa_collector.getContentType(),
                    rdfa_collector.main_entity_format,
                    rdfa_collector.getNamespaces(),
                    evidence=rdfa_collector.get_standard_evidence(),
                )
        except Exception as e:
            self.logger.info(
                self.ch.get_metric("metadata_properties")
                + " : RDFa metadata parsing exception, probably no RDFa embedded in HTML -:"
                + str(e)
            )
