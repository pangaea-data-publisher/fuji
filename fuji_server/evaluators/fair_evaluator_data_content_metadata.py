# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import mimetypes
import re

from fuji_server.evaluators.fair_evaluator import FAIREvaluator
from fuji_server.helper.metadata_collector import MetaDataCollector
from fuji_server.helper.mime_helper import GENERIC_TYPES, content_type_family, normalize_content_type
from fuji_server.models.data_content_metadata import DataContentMetadata
from fuji_server.models.data_content_metadata_output import DataContentMetadataOutput
from fuji_server.models.data_content_metadata_output_inner import DataContentMetadataOutputInner

# vocabularies (owl:Ontology, skos:ConceptScheme, skos:Collection, schema:DefinedTermSet) are evaluated like datasets
VOCABULARY_RESOURCE_TYPES = frozenset({"ontology", "conceptscheme", "collection", "definedtermset"})

# size units: exponent and possible bases (kB, MB ... are used for 1000 and 1024)
SIZE_UNITS = {
    "": (0, (1,)),
    "b": (0, (1,)),
    "byte": (0, (1,)),
    "bytes": (0, (1,)),
    "k": (1, (1000, 1024)),
    "kb": (1, (1000, 1024)),
    "kib": (1, (1024,)),
    "m": (2, (1000, 1024)),
    "mb": (2, (1000, 1024)),
    "mib": (2, (1024,)),
    "g": (3, (1000, 1024)),
    "gb": (3, (1000, 1024)),
    "gib": (3, (1024,)),
    "t": (4, (1000, 1024)),
    "tb": (4, (1000, 1024)),
    "tib": (4, (1024,)),
}


class FAIREvaluatorDataContentMetadata(FAIREvaluator):
    """
    A class to evaluate whether the metadata specifies the content of the data (R1.01MD). A child class of FAIREvaluator.
    ...

    Methods
    -------
    evaluate()
        This method will evaluate the metadata that specifies the content of the data, e.g., resource type and links. In addition, the metadata includes
        verifiable data descriptor file info (size and type) and the measured variables observation types will also be evaluated.
    """

    def __init__(self, fuji_instance):
        FAIREvaluator.__init__(self, fuji_instance)
        if self.fuji.metric_helper.get_metric_version() >= 0.8:
            metric = "FsF-R1-01M"
        else:
            metric = "FsF-R1-01MD"
        self.set_metric(metric)
        self.data_content_descriptors = []
        self.test_passed = []

    def subtestDataContentInfoGiven(self):
        test_result = False
        test_score = self.getTestConfigScore(self.metric_identifier + "-1b")
        if isinstance(self.fuji.content_identifier, dict):
            if len(self.fuji.content_identifier) > 0:
                self.setMetricTestResults(self.metric_identifier + "-1b", test_score, "pass")
        return test_result

    def subtestResourceTypeGiven(self):
        test_result = False
        test_score = self.getTestConfigScore(self.metric_identifier + "-1a")
        is_dataset = False
        is_vocabulary = False
        valid_type_found = False
        any_type_found = False
        resource_types = self.fuji.metadata_merged.get("object_type")
        found_resource_types = []
        valid_resource_types = []
        if resource_types:
            any_type_found = True
            if not isinstance(resource_types, list):
                resource_types = [resource_types]

            for resource_type in resource_types:
                resource_type = str(resource_type).lower()
                if str(resource_type).startswith("http"):
                    # http://schema.org/Dataset, http://www.w3.org/2002/07/owl#Ontology
                    resource_type = re.split(r"[/#]", resource_type.rstrip("/#"))[-1]
                found_resource_types.append(resource_type)
                if "dataset" in resource_type:
                    is_dataset = True
                    valid_type_found = True
                if resource_type in VOCABULARY_RESOURCE_TYPES:
                    is_vocabulary = True
                if (
                    str(resource_type).lower() in self.fuji.VALID_RESOURCE_TYPES
                    # or resource_type in self.fuji.SCHEMA_ORG_CONTEXT
                ):
                    valid_type_found = True
                    valid_resource_types.append(resource_type)
            # in case a selection of valid resource types are give in config file this would have to be changed
            if self.fuji.metric_helper.get_metric_version() < 0.8:
                if valid_type_found:
                    test_result = True
                    output_types = valid_resource_types
            # after version 0.8 this is no longer tested
            else:
                if any_type_found:
                    test_result = True
                    output_types = resource_types

            if test_result:
                self.output.object_type = str(output_types)
                self.setMetricTestResults(self.metric_identifier + "-1a", test_score, "pass")
            # actually another subtest...
            if valid_type_found:
                self.logger.log(
                    self.fuji.LOG_SUCCESS,
                    self.metric_identifier
                    + " : Valid resource type (e.g. subtype of schema.org/CreativeWork, DCMI Type  or DataCite resourceType) specified -: {}".format(
                        str(valid_resource_types)
                    ),
                )
            else:
                self.logger.info(
                    self.metric_identifier
                    + " : Unknown resource type (expected: subtype of schema.org/CreativeWork, DCMI Type  or DataCite resourceType) specified -: "
                    + str(found_resource_types)
                )
            if is_vocabulary and not is_dataset:
                self.logger.info(
                    self.metric_identifier
                    + " : The evaluated resource identifies itself as a vocabulary or ontology -: "
                    + str(found_resource_types)
                )
            elif not is_dataset:
                self.logger.error(
                    self.metric_identifier
                    + " : The evaluated resource does not identify itself as a “dataset” but as "
                    + str(found_resource_types)
                    + ", so F-UJI may not be the right tool for this type of resource "
                )
        else:
            self.logger.warning(
                self.metric_identifier
                + " : No resource type given (expected: subtype of schema.org/CreativeWork, DCMI Type  or DataCite resourceType)"
            )
            self.logger.error(
                self.metric_identifier
                + " : The evaluated resource does not identify itself as a “dataset” so F-UJI may not be the right tool for this type of resource "
            )

        return test_result

    def testMinimalInformationAboutDataContentAvailable(self):
        test_result = False
        if self.isTestDefined(self.metric_identifier + "-1"):
            test_score = self.getTestConfigScore(self.metric_identifier + "-1")
            if self.subtestResourceTypeGiven():
                test_result = True
                self.setMetricTestResults(self.metric_identifier + "-1", test_score, "pass")
            if self.fuji.metric_helper.get_metric_version() < 0.8:
                if self.subtestDataContentInfoGiven():
                    test_result = True
                    self.setMetricTestResults(self.metric_identifier + "-1", test_score, "pass")
            if test_result and self.metric_identifier + "-1" not in self.test_passed:
                self.test_passed.append(self.metric_identifier + "-1")
                self.score.earned += test_score
                self.maturity = self.getTestConfigMaturity(
                    self.metric_identifier + "-1"
                )  # self.metric_tests.get(self.metric_identifier + '-1').metric_test_maturity_config
        return test_result

    def subtestDataTypeAndSizeGiven(self, test_data_content_url):
        test_result = False
        if test_data_content_url:
            data_object = self.fuji.content_identifier.get(test_data_content_url)
            if data_object.get("claimed_content_type") and data_object.get("claimed_content_size"):
                test_result = True
                self.setMetricTestResults(self.metric_identifier + "-2a", 0, "pass")
                self.logger.log(
                    self.fuji.LOG_SUCCESS,
                    self.metric_identifier
                    + f" : Found file size and type specified in metadata for -: {test_data_content_url}",
                )
            elif data_object.get("claimed_service"):
                self.logger.info(
                    f"{self.metric_identifier} : Skipping file size test for service -: {test_data_content_url}"
                )
            elif not data_object.get("claimed_content_type"):
                self.logger.info(
                    f"{self.metric_identifier} : NO info about file type available in given metadata for -: {test_data_content_url}"
                )
            else:
                self.logger.info(
                    f"{self.metric_identifier} : NO info about file size available in given metadata for -: {test_data_content_url}"
                )
        return test_result

    def resource_level_type(self):
        """Type at object (whole resource) level: object_format, else the types of the data links in the metadata."""
        object_format = self.fuji.metadata_merged.get("object_format")
        if object_format:
            return object_format
        links = self.fuji.metadata_merged.get("object_content_identifier") or []
        types = []
        for link in links if isinstance(links, list) else [links]:
            link_type = link.get("type") if isinstance(link, dict) else None
            if link_type and str(link_type) not in types:
                types.append(str(link_type))
        if len(types) == 1:
            return types[0]
        return types or None

    def testRessourceDataTypeAndSizeGiven(self):  # testind data set level mime and file size e.g. in DC or DataCite
        """Size and type given at object (whole resource) level, also if data files are accessible (e.g. a size
        of the whole dataset next to data links without sizes). Type: object_format or the types of the data links.
        """
        test_result = False
        if not self.isTestDefined(self.metric_identifier + "-2"):
            return test_result
        test_score = self.getTestConfigScore(self.metric_identifier + "-2")
        object_size = self.fuji.metadata_merged.get("object_size")
        object_type = self.resource_level_type()
        if object_size and object_type:
            test_result = True
            self.logger.log(
                self.fuji.LOG_SUCCESS,
                self.metric_identifier
                + f" : Found file size and type specified in metadata at object (whole resource) level -: "
                f"(size: {object_size}, type: {object_type})",
            )
        elif object_size:
            self.logger.info(
                self.metric_identifier + f" : Found size at object (whole resource) level but no type -: {object_size}"
            )
        if test_result and self.metric_identifier + "-2" not in self.test_passed:
            resource_filesize_inner = DataContentMetadataOutputInner()
            resource_filesize_inner.descriptor = "file (object) size"
            resource_filesize_inner.descriptor_value = object_size
            self.data_content_descriptors.append(resource_filesize_inner)
            resource_filetype_inner = DataContentMetadataOutputInner()
            resource_filetype_inner.descriptor = "file (object) type"
            resource_filetype_inner.descriptor_value = object_type
            self.data_content_descriptors.append(resource_filetype_inner)
            self.test_passed.append(self.metric_identifier + "-2")
            self.score.earned += test_score
            self.setMetricTestResults(self.metric_identifier + "-2", test_score, "pass")
            self.maturity = self.metric_tests.get(self.metric_identifier + "-2").metric_test_maturity_config
        return test_result

    def subtestServiceProtocolServiceEndpointGiven(self, test_data_content_url):
        test_result = False
        if test_data_content_url:
            data_object = self.fuji.content_identifier.get(test_data_content_url)
            if data_object.get("claimed_service") and data_object.get("url"):
                test_result = True
                self.setMetricTestResults(self.metric_identifier + "-2c", 0, "pass")
                self.logger.log(
                    self.fuji.LOG_SUCCESS,
                    self.metric_identifier
                    + f" : Found data service endpoint and protocol specified in metadata for -: {test_data_content_url}",
                )
            elif not data_object.get("claimed_service"):
                self.logger.info(
                    f"{self.metric_identifier} : NO info about data service endpoint available in given metadata for -: {test_data_content_url}"
                )
        return test_result

    def subtestMeasuredVariablesGiven(self):
        test_result = False
        if self.fuji.metadata_merged.get("measured_variable"):
            test_result = True
            self.setMetricTestResults(self.metric_identifier + "-2b", 0, "pass")
            self.logger.log(
                self.fuji.LOG_SUCCESS,
                self.metric_identifier
                + " : Found measured variables or observations (aka parameters) as content descriptor",
            )
        return test_result

    def testMeasuredVariablesGiven(self):
        test_result = False
        if self.isTestDefined(self.metric_identifier + "-3"):
            test_score = self.getTestConfigScore(self.metric_identifier + "-3")
            test_result = self.subtestMeasuredVariablesGiven()
            if test_result and self.metric_identifier + "-3" not in self.test_passed:
                self.test_passed.append(self.metric_identifier + "-3")
                self.score.earned += test_score
                self.setMetricTestResults(self.metric_identifier + "-3", test_score, "pass")
                self.maturity = self.metric_tests.get(self.metric_identifier + "-3").metric_test_maturity_config
            return test_result
        return test_result

    def testVerifiableDataDescriptorsAvailable(self, test_data_content_url):
        test_result = False
        if self.isTestDefined(self.metric_identifier + "-2"):
            test_score = self.getTestConfigScore(self.metric_identifier + "-2")
            if test_data_content_url:
                if self.subtestDataTypeAndSizeGiven(test_data_content_url):
                    test_result = True
                if self.subtestServiceProtocolServiceEndpointGiven(test_data_content_url):
                    test_result = True
                if self.fuji.metric_helper.get_metric_version() < 0.8:
                    if self.subtestMeasuredVariablesGiven():
                        test_result = True
            if test_result and self.metric_identifier + "-2" not in self.test_passed:
                self.test_passed.append(self.metric_identifier + "-2")
                self.score.earned += test_score
                self.setMetricTestResults(self.metric_identifier + "-2", test_score, "pass")
                self.maturity = self.metric_tests.get(self.metric_identifier + "-2").metric_test_maturity_config
        return test_result

    @staticmethod
    def size_matches(claimed_size, found_size):
        """Whether a size given in the metadata ("2048", "130.05 MB", "1,2 GiB") fits the size in bytes found.
        Without unit (or in bytes) the sizes must be equal; with a unit the found size, converted into that unit
        (kB, MB ... as 1000 or 1024), must round to the given value. Raises ValueError if a size is not readable."""
        match = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*([A-Za-z]*)\s*", str(claimed_size))
        if not match or match[2].lower() not in SIZE_UNITS:
            raise ValueError(f"unreadable size: {claimed_size}")
        number = match[1].replace(",", ".")
        found = float(found_size)
        exponent, bases = SIZE_UNITS[match[2].lower()]
        if exponent == 0:
            return int(float(number)) == int(found)
        decimals = len(number.split(".")[1]) if "." in number else 0
        tolerance = 0.5 * 10**-decimals + 1e-9
        return any(abs(found / base**exponent - float(number)) <= tolerance for base in bases)

    # claimed types which are plain text (besides text/*): s-uji identifies them as text/plain
    TEXT_APPLICATION_TYPES = {
        "application/csv",
        "application/x-yaml",
        "application/yaml",
        "application/sql",
        "application/javascript",
        "application/x-ndjson",
    }

    @staticmethod
    def type_variants(mime):
        """'text/x-csv' -> {'text/x-csv', 'text/csv'}: experimental types (x- / x. prefix) also match without it."""
        if not mime:
            return set()
        return {mime, re.sub(r"/[xX][-.]", "/", mime, count=1)}

    @staticmethod
    def normalize_claimed_type(value):
        """Type given in the metadata -> lower case 'type/subtype' or None. Accepts lists (first value), parameters,
        IANA media type URLs and format names or extensions ('CSV', '.nc')."""
        if isinstance(value, (list, tuple, set)):
            value = next((v for v in value if v), None)
        value = normalize_content_type(MetaDataCollector.normalize_media_type(value)) if value else None
        if value and "/" not in value and re.match(r"^\.?[a-z0-9]{1,10}$", value):
            value = mimetypes.guess_type("file." + value.lstrip("."))[0]
        return value

    def check_claimed_type(self, claimed, detected):
        """Does the type given in the metadata (claimed) match the downloaded content (detected_content_types)?

        "detected": the claimed type (or its variant without x- prefix) was identified in the content
        "consistent": the content was only identified generically and fits the claimed type: plain text for a text
            format (s-uji identifies CSV, TSV ... as text/plain), generic JSON or XML for a JSON or XML format
        "not_identifiable": the type of the content could not be identified (e.g. a binary format s-uji does not know)
        "contradicts": the content is something else (e.g. an HTML login page instead of a CSV file)
        None: no claimed type."""
        if not claimed:
            return None
        if not detected:
            return "not_identifiable"
        claimed_variants = self.type_variants(claimed)
        if any(claimed_variants & self.type_variants(d) for d in detected):
            return "detected"
        first = detected[0]
        claimed_family = content_type_family(claimed)
        if first == "text/plain":
            is_text = claimed.startswith("text/") or claimed in self.TEXT_APPLICATION_TYPES
            if is_text and claimed_family not in ("html", "json", "xml"):
                return "consistent"
        elif first in GENERIC_TYPES and content_type_family(first) == claimed_family:
            return "consistent"
        return "contradicts"

    def testSizeAndTypeOrProtocolMatchesMetadata(self, test_data_content_url):
        test_result = False
        size_matches = False
        type_matches = False
        do_score = True
        if self.fuji.metric_helper.get_metric_version() >= 0.8:
            do_score = False
        protocol_matches = False
        if self.isTestDefined(self.metric_identifier + "-3") or not do_score:
            test_score = self.getTestConfigScore(self.metric_identifier + "-3")
            data_object = self.fuji.content_identifier.get(test_data_content_url)
            claimed_raw = data_object.get("claimed_content_type")
            # compared: normalised type (or the lower case value, e.g. a format name); reported: the given value
            claimed_type = self.normalize_claimed_type(claimed_raw)
            if not claimed_type and claimed_raw:
                claimed_type = str(claimed_raw).strip().lower()
            claimed_given = str(claimed_raw).split(";")[0].strip() if claimed_raw else claimed_raw
            claimed_size = data_object.get("claimed_content_size")
            claimed_service = data_object.get("claimed_service")
            declared_type = data_object.get("declared_content_type")
            detected_types = data_object.get("detected_content_types") or []
            if claimed_type or claimed_size or claimed_service:
                if claimed_size and not claimed_service:
                    found_size = data_object.get("content_size")
                    if data_object.get("truncated") and data_object.get("declared_content_size"):
                        found_size = data_object.get("declared_content_size")
                        self.logger.info(
                            "{} : Since file was truncated will rely on content size given in HTTP header -:  {}".format(
                                self.metric_identifier, str(found_size)
                            )
                        )
                    try:
                        if self.size_matches(claimed_size, found_size):
                            size_matches = True
                            self.logger.info(
                                "{} : Sucessfully verified content size from downloaded file -: (expected: {}, found: {})".format(
                                    self.metric_identifier, str(claimed_size), str(found_size)
                                )
                            )
                        else:
                            self.logger.warning(
                                "{} : Could not verify content size from downloaded file -: (expected: {}, found: {})".format(
                                    self.metric_identifier, str(claimed_size), str(found_size)
                                )
                            )
                        data_content_filesize_inner = DataContentMetadataOutputInner()
                        data_content_filesize_inner.descriptor = "file size"
                        data_content_filesize_inner.descriptor_value = claimed_size
                        data_content_filesize_inner.matches_content = size_matches
                        self.data_content_descriptors.append(data_content_filesize_inner)
                    except Exception:
                        self.logger.warning(
                            "{} : Could not verify content size from downloaded file -: (expected: {}, found: {})".format(
                                self.metric_identifier, str(claimed_size), str(found_size)
                            )
                        )
                if not claimed_service:
                    # the type is verified by the content only (detected_content_types), not by the HTTP header
                    check = self.check_claimed_type(claimed_type, detected_types)
                    found = f"via s-uji {detected_types}, declared by the server {declared_type}"
                    if check == "detected":
                        type_matches = True
                        self.logger.info(
                            f"{self.metric_identifier} : Sucessfully verified content type from downloaded file -: "
                            f"(expected: {claimed_type}, found: {found})"
                        )
                    elif check == "consistent":
                        type_matches = True
                        self.logger.info(
                            f"{self.metric_identifier} : Content type consistent with downloaded file, identified "
                            f"generically -: (expected: {claimed_type}, found: {found})"
                        )
                    elif check == "not_identifiable":
                        self.logger.warning(
                            f"{self.metric_identifier} : Could not verify content type, the type of the downloaded "
                            f"file could not be identified -: (expected: {claimed_type}, found: {found})"
                        )
                    elif check == "contradicts":
                        self.logger.warning(
                            f"{self.metric_identifier} : Could not verify content type from downloaded file -: "
                            f"(expected: {claimed_type}, found: {found})"
                        )
                else:
                    # services commonly answer with XML or JSON (JSON-LD, linkset ...)
                    if detected_types and content_type_family(detected_types[0]) in ("xml", "json"):
                        protocol_matches = True
                        self.logger.info(
                            "{} : Sucessfully verified commonly used protocol mime type -: (expected: XML or JSON, found: via s-uji {})".format(
                                self.metric_identifier, str(detected_types)
                            )
                        )
                        data_content_protocol_inner = DataContentMetadataOutputInner()
                        data_content_protocol_inner.descriptor = "data protocol"
                        data_content_protocol_inner.descriptor_value = claimed_service
                        data_content_protocol_inner.matches_content = protocol_matches
                        self.data_content_descriptors.append(data_content_protocol_inner)
            if not claimed_service:
                data_content_filetype_inner = DataContentMetadataOutputInner()
                data_content_filetype_inner.descriptor = "file type"
                data_content_filetype_inner.descriptor_value = claimed_given
                data_content_filetype_inner.matches_content = type_matches
                self.data_content_descriptors.append(data_content_filetype_inner)
            else:
                data_content_endpoint_inner = DataContentMetadataOutputInner()
                data_content_endpoint_inner.descriptor = "endpoint"
                data_content_endpoint_inner.descriptor_value = data_object.get("url")
                data_content_endpoint_inner.matches_content = True
                self.data_content_descriptors.append(data_content_endpoint_inner)
                data_content_endpoint_type = DataContentMetadataOutputInner()
                data_content_endpoint_type.descriptor = "endpoint type"
                data_content_endpoint_type.descriptor_value = claimed_service
                data_content_endpoint_type.matches_content = True
                self.data_content_descriptors.append(data_content_endpoint_type)

            if (
                ((size_matches and type_matches) or protocol_matches)
                and self.metric_identifier + "-3" not in self.test_passed
                and do_score
            ):
                self.test_passed.append(self.metric_identifier + "-3")
                self.score.earned += test_score
                self.setMetricTestResults(self.metric_identifier + "-3", test_score, "pass")
                self.maturity = self.metric_tests.get(self.metric_identifier + "-3").metric_test_maturity_config
                test_result = True
        return test_result

    def testVariablesMatchMetadata(self, test_data_content_url):
        test_result = False
        do_score = True
        if self.fuji.metric_helper.get_metric_version() >= 0.8:
            do_score = False
        if self.isTestDefined(self.metric_identifier + "-4") or do_score:
            test_score = self.getTestConfigScore(self.metric_identifier + "-4")
            test_data_object = self.fuji.content_identifier.get(test_data_content_url)
            if test_data_object:
                if self.fuji.metadata_merged.get("measured_variable"):
                    if not test_data_object.get("test_data_content_text"):
                        self.logger.warning(
                            self.metric_identifier
                            + " : Could not verify measured variables found in data object content, content parsing failed"
                        )
                    for variable in self.fuji.metadata_merged["measured_variable"]:
                        variable_match = False
                        variable_metadata_inner = DataContentMetadataOutputInner()
                        variable_metadata_inner.descriptor = "measured_variable"
                        variable_metadata_inner.descriptor_value = variable
                        if test_data_object.get("test_data_content_text"):
                            if variable in test_data_object.get("test_data_content_text"):
                                test_result = True
                                variable_match = True
                                self.logger.log(
                                    self.fuji.LOG_SUCCESS,
                                    self.metric_identifier
                                    + " : Found specified measured variable in data object content -: "
                                    + str(variable),
                                )
                        variable_metadata_inner.matches_content = variable_match
                        self.data_content_descriptors.append(variable_metadata_inner)
                else:
                    self.logger.warning(
                        "FsF-R1-01MD : NO measured variables found in metadata, skip 'measured_variable' test."
                    )
                if test_result and self.metric_identifier + "-4" not in self.test_passed and do_score:
                    self.test_passed.append(self.metric_identifier + "-4")
                    self.score.earned += test_score
                    self.setMetricTestResults(self.metric_identifier + "-4", test_score, "pass")
                    self.maturity = self.metric_tests.get(self.metric_identifier + "-4").metric_test_maturity_config
        return test_result

    async def evaluate(self):
        self.result = DataContentMetadata(
            id=self.metric_number, metric_identifier=self.metric_identifier, metric_name=self.metric_name
        )
        self.output = DataContentMetadataOutput()
        test_status = "fail"

        if self.testMinimalInformationAboutDataContentAvailable():
            test_status = "pass"
        if isinstance(self.fuji.content_identifier, dict):
            if len(self.fuji.content_identifier) > 0:
                verified_urls = []  # [e for e, v in self.fuji.content_identifier.items() if v.get("verified")]
                if verified_urls:
                    test_data_content_urls = verified_urls
                else:
                    test_data_content_urls = list(self.fuji.content_identifier.keys())
                for test_data_content_url in test_data_content_urls:
                    if self.testVerifiableDataDescriptorsAvailable(test_data_content_url):
                        test_status = "pass"
                    if self.fuji.metric_helper.get_metric_version() >= 0.8:
                        if self.testMeasuredVariablesGiven():
                            test_status = "pass"
                    if self.testSizeAndTypeOrProtocolMatchesMetadata(test_data_content_url):
                        test_status = "pass"
                    if self.testVariablesMatchMetadata(test_data_content_url):
                        test_status = "pass"
                    # if self.subtestServiceProtocolServiceEndpointGiven(test_data_content_url):
                # size and type of the whole resource count also if the data files are accessible
                if self.testRessourceDataTypeAndSizeGiven():
                    test_status = "pass"
            else:
                self.logger.warning(
                    self.metric_identifier
                    + " : NO data object content available/accessible to perform file descriptors (type and size) tests"
                )
                if self.testRessourceDataTypeAndSizeGiven():
                    test_status = "pass"

        self.output.data_content_descriptor = self.data_content_descriptors
        self.result.output = self.output
        self.result.score = self.score
        self.result.metric_tests = self.metric_tests
        self.result.maturity = self.maturity
        self.result.test_status = test_status
        return self.result
