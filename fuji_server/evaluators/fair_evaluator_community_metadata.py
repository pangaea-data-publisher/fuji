# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

from tldextract import extract

from fuji_server.evaluators.fair_evaluator import FAIREvaluator
from fuji_server.helper.metadata_collector import EVIDENCE_DECLARED, EVIDENCE_ROOT, EVIDENCE_SECONDARY
from fuji_server.helper.metadata_helper import STANDARD_CATALOGUES, MetadataHelper
from fuji_server.helper.metadata_provider_csw import OGCCSWMetadataProvider
from fuji_server.helper.metadata_provider_oai import OAIMetadataProvider
from fuji_server.helper.metadata_provider_sparql import SPARQLMetadataProvider
from fuji_server.helper.preprocessor import Preprocessor
from fuji_server.models.community_endorsed_standard import CommunityEndorsedStandard
from fuji_server.models.community_endorsed_standard_output_inner import CommunityEndorsedStandardOutputInner


class FAIREvaluatorCommunityMetadata(FAIREvaluator):
    """
    A class to evaluate metadata that follows a standard recommended by the target research of the data (R.13-01M).
    A child class of FAIREvaluator.
    ...

    Methods
    -------
    evaluate()
        This method will evaluate whether the metadata follows community specific metadata standard listed in, e.g., re3data,
        or metadata follows community specific metadata standard using namespaces or schemas found in the provided metadata
        or the metadata service outputs.
    """

    def __init__(self, fuji_instance):
        self.pids_which_resolve = {}
        FAIREvaluator.__init__(self, fuji_instance)
        self.set_metric("FsF-R1.3-01M")
        self.community_standards_output = []
        self.found_metadata_standards = []
        self.valid_metadata_standards = []
        self.metadata_helper = MetadataHelper()

    def validate_service_url(self):
        # checks if service url and landing page url have same domain in order to avoid manipulations
        if self.fuji.metadata_service_url:
            service_url_parts = extract(self.fuji.metadata_service_url)
            landing_url_parts = extract(self.fuji.landing_url)
            service_domain = service_url_parts.domain + "." + service_url_parts.suffix
            landing_domain = landing_url_parts.domain + "." + landing_url_parts.suffix
            if landing_domain == service_domain:
                return True
            else:
                self.logger.warning(
                    "FsF-R1.3-01M : Service URL domain/subdomain does not match with landing page domain -: {}".format(
                        service_domain,
                    )
                )
                (
                    self.fuji.metadata_service_url,
                    self.fuji.csw_endpoint,
                    self.fuji.oaipmh_endpoint,
                    self.fuji.sparql_endpoint,
                ) = (None, None, None, None)
                return False
        else:
            return False

    EVIDENCE_ORDER = {EVIDENCE_DECLARED: 0, EVIDENCE_ROOT: 1, EVIDENCE_SECONDARY: 2}

    def collect_standard_evidence(self):
        """[(uri, level, document url)] of all harvested documents, declared before root before secondary.
        Namespaces which are in no document (e.g. added by the harvester itself) count as secondary."""
        evidence, seen = [], set()
        for document in self.fuji.metadata_unmerged or []:
            for entry in document.get("standard_evidence") or []:
                if isinstance(entry, dict) and entry.get("uri"):
                    evidence.append((str(entry["uri"]), entry.get("level"), document.get("url")))
        covered = {uri for uri, _level, _url in evidence}
        for uri in sorted({str(ns) for ns in self.fuji.namespace_uri or [] if isinstance(ns, str)} - covered):
            evidence.append((uri, EVIDENCE_SECONDARY, None))
        evidence.sort(key=lambda e: self.EVIDENCE_ORDER.get(e[1], len(self.EVIDENCE_ORDER)))
        result = []
        for uri, level, url in evidence:
            if uri not in seen:
                seen.add(uri)
                result.append((uri, level, url))
        return result

    def retrieve_metadata_standards_from_namespaces(self):
        """Metadata standards identified by the evidence in the harvested documents: declared (conformsTo,
        profile) and root (root element, JSON-LD context, type of the main entity) always count; secondary
        evidence (namespaces only used within a document) only if enabled in server.ini
        (metadata_standards_secondary_evidence)."""
        count_secondary = Preprocessor.metadata_standards_secondary_evidence
        nsstandards = []
        not_counted = {}  # standard name -> uri, found only by secondary evidence
        evidence = self.collect_standard_evidence()
        if evidence:
            self.logger.info(
                "FsF-R1.3-01M : Namespaces and schemas included in the metadata -: {}".format(
                    [f"{uri} ({level})" for uri, level, _url in evidence]
                )
            )
        for uri, level, url in evidence:
            if level == EVIDENCE_SECONDARY and not count_secondary:
                match = self.metadata_helper.match_metadatastandard_by_uri(uri)
                if match:
                    name = self.metadata_helper.get_metadata_standard_info(match.value).get("name")
                    not_counted.setdefault(name, uri)
                continue
            sinfo = self.get_metadata_standards_info(uri, "ns", level=level, document=url)
            if sinfo:
                self.found_metadata_standards.append(sinfo)
                if sinfo.get("type") == "disciplinary" and sinfo.get("name") not in nsstandards:
                    nsstandards.append(sinfo.get("name"))
        found_names = {s.get("name") for s in self.found_metadata_standards}
        not_counted = {name: uri for name, uri in not_counted.items() if name not in found_names}
        if not_counted:
            self.logger.info(
                "FsF-R1.3-01M : Metadata standards only used within the documents (secondary, not counted) -: {}".format(
                    [f"{name} - {uri}" for name, uri in not_counted.items()]
                )
            )
        if nsstandards:
            self.logger.info(
                "{} : Found metadata standards that are given as namespaces -: {}".format(
                    "FsF-R1.3-01M", str(set(nsstandards))
                )
            )

    async def retrieve_metadata_standards_from_sparql(self):
        if self.fuji.sparql_endpoint:
            self.logger.info(
                "{} : Use SPARQL endpoint to retrieve standards used by the repository -: {}".format(
                    "FsF-R1.3-01M", self.fuji.sparql_endpoint
                )
            )
            if self.fuji.uri_validator(self.fuji.sparql_endpoint):
                sparql_provider = SPARQLMetadataProvider(
                    endpoint=self.fuji.sparql_endpoint, logger=self.logger, metric_id="FsF-R1.3-01M"
                )
                standards_uris = await sparql_provider.getMetadataStandards()
                self.fuji.namespace_uri.extend(sparql_provider.getNamespaces())
                stds = []
                if standards_uris:
                    for sturi in list(set(standards_uris.values())):
                        sinfo = self.get_metadata_standards_info(sturi, "sparql")
                        if sinfo:
                            self.found_metadata_standards.append(sinfo)
                            if sinfo.get("type") == "disciplinary":
                                stds.append(sinfo.get("name"))
                if stds:
                    self.logger.log(
                        self.fuji.LOG_SUCCESS,
                        "{} : Found metadata standards that are listed in SPARQL endpoint -: {}".format(
                            "FsF-R1.3-01M", str(stds)
                        ),
                    )
            else:
                self.logger.info("{} : Invalid SPARQL endpoint".format("FsF-R1.3-01M"))

    async def retrieve_metadata_standards_from_csw(self):
        if self.fuji.csw_endpoint:
            self.logger.info(
                "{} : Use OGC CSW endpoint to retrieve standards used by the repository -: {}".format(
                    "FsF-R1.3-01M", self.fuji.csw_endpoint
                )
            )
            if self.fuji.uri_validator(self.fuji.csw_endpoint):
                csw_provider = OGCCSWMetadataProvider(
                    endpoint=self.fuji.csw_endpoint, logger=self.logger, metric_id="FsF-R1.3-01M"
                )
                standards_uris = await csw_provider.getMetadataStandards()
                self.fuji.namespace_uri.extend(csw_provider.getNamespaces())
                stds = []
                if standards_uris:
                    for sturi in list(set(standards_uris.values())):
                        sinfo = self.get_metadata_standards_info(sturi, "csw")
                        if sinfo:
                            self.found_metadata_standards.append(sinfo)
                            if sinfo.get("type") == "disciplinary":
                                stds.append(sinfo.get("name"))
                if stds:
                    self.logger.info(
                        "{} : Found metadata standards that are listed in OGC CSW endpoint -: {}".format(
                            "FsF-R1.3-01M", str(stds)
                        )
                    )
            else:
                self.logger.info("{} : Invalid OGC CSW endpoint".format("FsF-R1.3-01M"))

    async def retrieve_metadata_standards_from_oai_pmh(self):
        if self.fuji.oaipmh_endpoint:
            self.logger.info(
                "{} : Use OAI-PMH endpoint to retrieve standards used by the repository -: {}".format(
                    "FsF-R1.3-01M", self.fuji.oaipmh_endpoint
                )
            )
            if self.fuji.uri_validator(self.fuji.oaipmh_endpoint):
                oai_provider = OAIMetadataProvider(
                    endpoint=self.fuji.oaipmh_endpoint, logger=self.logger, metric_id="FsF-R1.3-01M"
                )
                standards_uris = await oai_provider.getMetadataStandards()
                self.fuji.namespace_uri.extend(oai_provider.getNamespaces())
                stds = []
                if standards_uris:
                    for sturi in list(set(standards_uris.values())):
                        sinfo = self.get_metadata_standards_info(sturi, "oai-pmh")
                        if sinfo:
                            self.found_metadata_standards.append(sinfo)
                            if sinfo.get("type") == "disciplinary":
                                stds.append(sinfo.get("name"))
                if stds:
                    self.logger.info(
                        "{} : Found metadata standards that are listed in OAI-PMH endpoint -: {}".format(
                            "FsF-R1.3-01M", str(stds)
                        )
                    )
            else:
                self.logger.info("{} : Invalid endpoint".format("FsF-R1.3-01M"))
        return True

    def retrieve_metadata_standards_from_re3data(self):
        if self.fuji.metadata_merged.get("datacite_client"):
            self.logger.info(
                "FsF-R1.3-01M : Trying to retrieve metadata info from re3data/datacite services using client id -: "
                + str(self.fuji.metadata_merged.get("datacite_client"))
            )
            if self.fuji.pid_scheme:
                repoHelper = self.fuji.repo_helper
                if not self.fuji.metadata_service_url:
                    self.logger.info(
                        "{} : Inferring metadata service endpoint (OAI, SPARQL) information and listed metadata formats through re3data/datacite services".format(
                            "FsF-R1.3-01M"
                        )
                    )
                    self.fuji.oaipmh_endpoint = repoHelper.getRe3MetadataAPIs().get("OAI-PMH")
                    self.fuji.sparql_endpoint = repoHelper.getRe3MetadataAPIs().get("SPARQL")
                    if self.fuji.oaipmh_endpoint or self.fuji.sparql_endpoint:
                        self.logger.info(
                            "{} : Found metadata service endpoint (OAI, SPARQL) listed in re3data record -: {}".format(
                                "FsF-R1.3-01M", (self.fuji.oaipmh_endpoint, self.fuji.sparql_endpoint)
                            )
                        )
                stds = []
                for sturi in repoHelper.getRe3MetadataStandards():
                    sinfo = self.get_metadata_standards_info(sturi, "re3data")
                    if sinfo:
                        self.found_metadata_standards.append(sinfo)
                        if sinfo.get("name") not in stds:
                            stds.append(sinfo.get("name"))
                self.logger.info(
                    "{} : Metadata standards listed in re3data record -: {}".format("FsF-R1.3-01M", str(stds))
                )
        else:
            self.logger.info(
                "FsF-R1.3-01M : No Datacite client id found, therefore skipping re3data metadata retrieval"
            )
            # verify the service url by domain matching
        self.validate_service_url()

    async def retrieve_metadata_standards_from_apis(self):
        if self.fuji.landing_url is not None:
            self.logger.info("FsF-R1.3-01M : Retrieving API and Standards")
            if self.fuji.metadata_service_url not in [None, ""]:
                self.logger.info(
                    "FsF-R1.3-01M : Metadata service endpoint ("
                    + str(self.fuji.metadata_service_type)
                    + ") provided as part of the assessment request -: "
                    + str(self.fuji.metadata_service_url)
                )
            self.retrieve_metadata_standards_from_re3data()
            # retrieve metadata standards info from oai-pmh
            await self.retrieve_metadata_standards_from_oai_pmh()
            # retrieve metadata standards info from OGC CSW
            await self.retrieve_metadata_standards_from_csw()
            # retrieve metadata standards info from SPARQL endpoint
            await self.retrieve_metadata_standards_from_sparql()
        else:
            self.logger.warning(
                "{} : Skipped external ressources (e.g. OAI, re3data) checks since landing page could not be resolved".format(
                    "FsF-R1.3-01M"
                )
            )

    def filter_community_metadata_standards(self, testid, found_metadata_standards):
        test_requirements = []
        if self.metric_tests[self.metric_identifier + str(testid)].metric_test_requirements:
            test_requirements = self.metric_tests[self.metric_identifier + str(testid)].metric_test_requirements[0]
        if test_requirements:
            community_standards = []
            if test_requirements.get("required"):
                test_required = []
                if isinstance(test_requirements.get("required"), list):
                    test_required = test_requirements.get("required")
                elif test_requirements.get("required").get("name"):
                    test_required = test_requirements.get("required").get("name")
                if not isinstance(test_required, list):
                    test_required = [test_required]
                if test_required:
                    self.logger.info(
                        "{0} : Will exclusively consider community specific metadata standards for {0}{1} which are specified in metrics -: {2}".format(
                            self.metric_identifier, str(testid), test_required
                        )
                    )
                    for rq_mstandard_id in list(test_required):
                        for kn_mstandard in found_metadata_standards:
                            # check if internal or external identifiers (RDA, fairsharing) are listed
                            if rq_mstandard_id in kn_mstandard.get(
                                "external_ids"
                            ) or rq_mstandard_id == kn_mstandard.get("id"):
                                community_standards.append(kn_mstandard.get("id"))
                    if len(community_standards) > 0:
                        self.logger.info(
                            "{} : Identifiers of community specific metadata standards found -: {}".format(
                                self.metric_identifier, community_standards
                            )
                        )
                    found_metadata_standards = [
                        x for x in found_metadata_standards if x.get("id") in community_standards
                    ]
        return found_metadata_standards

    def required_catalogues(self, testid):
        """Catalogues given by the metrics file (required: source) one of which has to list a standard,
        [] if there is no such requirement"""
        requirements = self.metric_tests[self.metric_identifier + str(testid)].metric_test_requirements or [{}]
        required = requirements[0].get("required")
        sources = required.get("source") if isinstance(required, dict) else None
        if isinstance(sources, str):
            sources = [sources]
        return [source for source in sources or [] if source in STANDARD_CATALOGUES]

    def testMultidisciplinarybutCommunityEndorsedMetadataDetected(self):
        test_status = False
        if self.isTestDefined(self.metric_identifier + "-3"):
            test_score = self.getTestConfigScore(self.metric_identifier + "-3")
            generic_found = False
            found_metadata_standards = self.filter_community_metadata_standards("-3", self.found_metadata_standards)
            catalogues = self.required_catalogues("-3")
            not_listed = []
            for found_standard in found_metadata_standards:
                if self.fuji.metric_helper.get_metric_version() < 0.8:
                    if found_standard.get("type") == "generic":
                        generic_found = True
                        if found_standard not in self.valid_metadata_standards:
                            self.valid_metadata_standards.append(found_standard)
                else:
                    if found_standard.get("type") == "generic" and found_standard.get("source") == "ns":
                        if catalogues and not set(catalogues) & set(found_standard.get("listed_in") or {}):
                            not_listed.append(found_standard.get("name"))
                            continue
                        generic_found = True
                        if found_standard not in self.valid_metadata_standards:
                            self.valid_metadata_standards.append(found_standard)
            if not_listed:
                self.logger.info(
                    "FsF-R1.3-01M : Non-disciplinary standards not counted, not listed in {} -: {}".format(
                        " or ".join(STANDARD_CATALOGUES[catalogue] for catalogue in catalogues),
                        sorted(set(not_listed)),
                    )
                )
            if generic_found:
                if self.fuji.metric_helper.get_metric_version() < 0.8:
                    self.logger.log(
                        self.fuji.LOG_SUCCESS,
                        "FsF-R1.3-01M : Found non-disciplinary standards using namespaces or schemas found in re3data record or via provided metadata or metadata services outputs",
                    )
                else:
                    self.logger.info(
                        "FsF-R1.3-01M : Found non-disciplinary but community endorsed standards using namespaces or schemas in provided metadata "
                    )
                self.setMetricTestResults(self.metric_identifier + "-3", test_score, "pass")
                self.maturity = self.metric_tests.get(self.metric_identifier + "-3").metric_test_maturity_config
                self.score.earned = test_score
                test_status = True
        return test_status

    def testCommunitySpecificMetadataDetectedviaRe3Data(self):
        if self.isTestDefined(self.metric_identifier + "-2"):
            test_score = self.getTestConfigScore(self.metric_identifier + "-2")
            specific_found = False
            found_metadata_standards = self.filter_community_metadata_standards("-2", self.found_metadata_standards)
            for found_standard in found_metadata_standards:
                if found_standard.get("type") == "disciplinary" and found_standard.get("source") == "re3data":
                    specific_found = True
                    if found_standard not in self.valid_metadata_standards:
                        self.valid_metadata_standards.append(found_standard)
            if specific_found:
                self.logger.log(
                    self.fuji.LOG_SUCCESS,
                    "FsF-R1.3-01M : Found disciplinary standard listed in the re3data record of the responsible repository",
                )
                self.setMetricTestResults(self.metric_identifier + "-2", test_score, "pass")
                self.maturity = self.metric_tests.get(self.metric_identifier + "-2").metric_test_maturity_config
                self.score.earned = test_score
                return True
        else:
            return False

    def testCommunitySpecificMetadataDetectedviaNamespaces(self):
        test_status = False
        if self.isTestDefined(self.metric_identifier + "-1"):
            test_score = self.getTestConfigScore(self.metric_identifier + "-1")
            specific_found = False
            found_metadata_standards = self.filter_community_metadata_standards("-1", self.found_metadata_standards)
            for found_standard in found_metadata_standards:
                if self.fuji.metric_helper.get_metric_version() < 0.8:
                    if found_standard.get("type") == "disciplinary" and found_standard.get("source") != "re3data":
                        specific_found = True
                        if found_standard not in self.valid_metadata_standards:
                            self.valid_metadata_standards.append(found_standard)
                else:
                    if found_standard.get("type") == "disciplinary" and found_standard.get("source") == "ns":
                        specific_found = True
                        if found_standard not in self.valid_metadata_standards:
                            self.valid_metadata_standards.append(found_standard)

            if specific_found:
                if self.fuji.metric_helper.get_metric_version() < 0.8:
                    self.logger.log(
                        self.fuji.LOG_SUCCESS,
                        "FsF-R1.3-01M : Found disciplinary standard using namespaces or schemas found in provided metadata or metadata services outputs ",
                    )
                else:
                    self.logger.log(
                        self.fuji.LOG_SUCCESS,
                        "FsF-R1.3-01M : Found disciplinary standard using namespaces or schemas found in provided metadata ",
                    )
                self.setMetricTestResults(self.metric_identifier + "-1", test_score, "pass")
                self.maturity = self.metric_tests.get(self.metric_identifier + "-1").metric_test_maturity_config
                self.score.earned = test_score
                test_status = True
        return test_status

    def get_metadata_standards_info(self, uri, source, level=None, document=None):
        match = self.metadata_helper.match_metadatastandard_by_uri(uri)
        if match:
            metadata_info = self.metadata_helper.get_metadata_standard_info(match.value)
            # rule: exact, prefix (URI below a registered namespace or schema location) or pattern
            how = match.rule if match.rule == "exact" else f"{match.rule} {match.matched}"
            if level:
                # evidence level and the document it was found in
                how = f"{how}, {level}" + (f" in {document}" if document else "")
            if metadata_info.get("type") == "generic":
                listed_in = [STANDARD_CATALOGUES[catalogue] for catalogue in metadata_info.get("listed_in") or {}]
                self.logger.info(
                    "FsF-R1.3-01M : Found non-disciplinary standard ({}) -: via {}: {} - {} ({})".format(
                        "listed in " + " and ".join(listed_in) if listed_in else "not listed in a catalogue",
                        str(source),
                        metadata_info.get("name"),
                        uri,
                        how,
                    )
                )
            elif metadata_info.get("type") is None:
                self.logger.info(
                    "FsF-R1.3-01M : Found standard without field of science, not counted -: via {}: {} - {} ({})".format(
                        str(source), metadata_info.get("name"), uri, how
                    )
                )
            else:
                self.logger.info(
                    "FsF-R1.3-01M : Found disciplinary standard -: via {} : {} - {} ({})".format(
                        str(source), metadata_info.get("name"), uri, how
                    )
                )
            metadata_info["uri"] = uri
            metadata_info["source"] = source
            if level:
                metadata_info["evidence"] = level
            return metadata_info
        else:
            return {}

    async def evaluate(self):
        self.community_standards_output: list[CommunityEndorsedStandardOutputInner] = []

        self.retrieve_metadata_standards_from_namespaces()
        await self.retrieve_metadata_standards_from_apis()
        self.result = CommunityEndorsedStandard(
            id=self.metric_number, metric_identifier=self.metric_identifier, metric_name=self.metric_name
        )

        if self.testMultidisciplinarybutCommunityEndorsedMetadataDetected():
            self.result.test_status = "pass"
        if self.testCommunitySpecificMetadataDetectedviaRe3Data():
            self.result.test_status = "pass"
        if self.testCommunitySpecificMetadataDetectedviaNamespaces():
            self.result.test_status = "pass"
        for found_standard in self.valid_metadata_standards:
            out = CommunityEndorsedStandardOutputInner()
            out.metadata_standard = found_standard.get("name")  # use here original standard uri detected
            out.subject_areas = found_standard.get("subject")
            out.url = found_standard.get("uri")
            out.type = found_standard.get("type")
            out.source = found_standard.get("catalogue")
            self.community_standards_output.append(out)
        if not self.community_standards_output:
            self.logger.warning("FsF-R1.3-01M : Unable to determine community standard(s)")
        self.result.metric_tests = self.metric_tests
        self.result.score = self.score
        self.result.maturity = self.maturity
        self.result.output = self.community_standards_output
        return self.result
