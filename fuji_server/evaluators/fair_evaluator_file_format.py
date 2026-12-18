# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import mimetypes
import re

from fuji_server.evaluators.fair_evaluator import FAIREvaluator
from fuji_server.helper.metadata_collector import MetaDataCollector
from fuji_server.models.data_file_format import DataFileFormat
from fuji_server.models.data_file_format_output import DataFileFormatOutput
from fuji_server.models.data_file_format_output_inner import DataFileFormatOutputInner


class FAIREvaluatorFileFormat(FAIREvaluator):
    """
    A class to evaluate whether the data is available in a file format recommended by the target research community (R1.3-02D).
    A child class of FAIREvaluator.
    ...

    Methods
    -------
    evaluate()
        This method will evaluate whether the data format is available in a long-term format (as defined in ISO/TR 22299)
        or in open format (see e.g., https://en.wikipedia.org/wiki/List_of_open_formats) or in a scientific file format.
    """

    def __init__(self, fuji_instance):
        FAIREvaluator.__init__(self, fuji_instance)
        self.set_metric(["FsF-R1.3-02D", "FRSM-10-I1"])

        self.metric_test_map = {  # overall map
            "testCommunityFileFormatUsed": ["FsF-R1.3-02D-1"],
            "testFormatDocumented": ["FRSM-10-I1-1", "FRSM-10-I1-CESSDA-1"],
            "testFormatOpen": ["FRSM-10-I1-2"],
            "testSchemaReference": ["FRSM-10-I1-3"],
            "testCompliesWithCommunityStandard": ["FRSM-10-I1-CESSDA-2"],
            "testApiCompliance": ["FRSM-10-I1-CESSDA-3"],
        }
        self.data_file_list = []

    # types that say nothing about the format of a file
    GENERIC_MIME_TYPES = [
        "application/octet-stream",
        "binary/octet-stream",
        "application/binary",
        "application/download",
        "application/x-download",
        "application/force-download",
    ]
    MIME_TYPE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9!#$&^_.+-]*/[a-z0-9][a-z0-9!#$&^_.+-]*$")

    def normalize_mime_type(self, value):
        """MIME type given in metadata, HTTP header or by Tika -> lower case 'type/subtype' or None.

        Accepts lists (first value), parameters ('text/csv; charset=utf-8'), IANA media type URLs,
        upper case ('Text/CSV') and plain format names or extensions ('CSV', 'netCDF', '.nc')."""
        if isinstance(value, (list, tuple, set)):
            value = next((v for v in value if v), None)
        if value is None:
            return None
        value = MetaDataCollector.normalize_media_type(str(value)).split(";", 1)[0].strip().lower()
        if self.MIME_TYPE_PATTERN.match(value):
            return value
        if re.match(r"^\.?[a-z0-9]{1,10}$", value):
            return mimetypes.guess_type("file." + value.lstrip("."))[0]
        return None

    def get_data_files(self):
        """Data files to check: the downloaded sample (content_identifier, including files that could not be
        retrieved) or, if no data was harvested, the data links given in the metadata."""
        if self.fuji.content_identifier:
            return list(self.fuji.content_identifier.values())
        contents = self.fuji.metadata_merged.get("object_content_identifier") or []
        if isinstance(contents, dict):
            contents = [contents]
        return [
            {"url": c.get("url"), "claimed_content_type": c.get("type")}
            for c in contents
            if isinstance(c, dict) and c.get("url")
        ]

    def setFileFormatDict(self):
        """{mime type: url} of the data files from two sources:

        claimed_content_type: the type given in the metadata - trusted also if the content does not verify it
            (a login page in between, a provider failing to deliver the content)
        detected_content_types: the types identified by s-uji in the downloaded data (the formats of the files in
            an archive), also as variants without x- prefix

        The Content-Type of the HTTP response (declared_content_type) and the file name are not used: the header is
        a matter of server configuration."""
        mime_url_pair = {}
        data_files = self.get_data_files()
        if not data_files:
            return mime_url_pair
        if self.fuji.content_identifier:
            self.logger.info(
                f"{self.metric_identifier} : Data content identifier provided -: {[f.get('url') for f in data_files]}"
            )
        else:
            self.logger.info(
                f"{self.metric_identifier} : Data content (not retrieved) identifier provided -: "
                f"{[f.get('url') for f in data_files]}"
            )
        archive_types = self.fuji.ARCHIVE_MIMETYPES or []
        for data_file in data_files:
            url = data_file.get("url")
            if not url:
                continue
            claimed_type = self.normalize_mime_type(data_file.get("claimed_content_type"))
            if claimed_type in self.GENERIC_MIME_TYPES:
                claimed_type = None
            detected_types = []
            for detected_type in data_file.get("detected_content_types") or []:
                detected_type = self.normalize_mime_type(detected_type)
                if detected_type and detected_type not in self.GENERIC_MIME_TYPES:
                    if detected_type not in detected_types:
                        detected_types.append(detected_type)
            if claimed_type:
                self.logger.info(f"{self.metric_identifier} : Found mime type in metadata -: {claimed_type} ({url})")
            if claimed_type and claimed_type.startswith("text/") and detected_types[:1] == ["text/plain"]:
                # s-uji identifies CSV, TSV ... as plain text: the more specific text type given is kept alone
                detected_types = detected_types[1:]

            # archive: given as such in the metadata or identified as such in the downloaded file
            archive_type = claimed_type if claimed_type in archive_types else None
            if not archive_type and detected_types and detected_types[0] in archive_types:
                archive_type = detected_types[0]
            if detected_types:
                self.logger.info(
                    f"{self.metric_identifier} : Mime type identified in the downloaded file -: "
                    f"{detected_types} ({url})"
                )
                content_types = [t for t in detected_types if t not in archive_types]
                if archive_type:
                    # the formats of the files in the archive count (see archive_members, FsF-R1-01MD)
                    member_names = [m.get("name") for m in data_file.get("archive_members") or []]
                    self.logger.info(
                        f"{self.metric_identifier} : Archiving/compression format -: {archive_type}, "
                        f"formats of the enclosed files (see FsF-R1-01MD) -: {content_types} {member_names}"
                    )
                    types = content_types
                    if not content_types:
                        # not verified: the type given in the metadata is trusted
                        types = [claimed_type] if claimed_type else []
                        self.logger.warning(
                            f"{self.metric_identifier} : Content of the archive could not be identified (see "
                            f"FsF-R1-01MD), relying on the mime type given in the metadata -: {claimed_type} ({url})"
                        )
                elif (
                    claimed_type
                    and claimed_type not in detected_types
                    and set(detected_types) <= {"text/html", "application/xhtml+xml"}
                    and claimed_type not in ("text/html", "application/xhtml+xml")
                ):
                    # not verified: the type given in the metadata is trusted
                    self.logger.warning(
                        f"{self.metric_identifier} : Content type not verified, an HTML page (login page or "
                        f"similar) was retrieved instead of -: {claimed_type}, relying on the mime type given in "
                        f"the metadata ({url})"
                    )
                    types = [claimed_type]
                else:
                    types = ([claimed_type] if claimed_type else []) + detected_types
            elif claimed_type:
                if data_file.get("content_size"):
                    # downloaded, but s-uji could not identify the type (e.g. a binary format it does not know)
                    self.logger.info(
                        f"{self.metric_identifier} : Mime type of the downloaded file could not be identified, "
                        f"relying on the mime type given in the metadata -: {claimed_type} ({url})"
                    )
                types = [claimed_type]
            else:
                self.logger.info(
                    f"{self.metric_identifier} : Could not determine the mime type of -: {url} (none given in the "
                    f"metadata, none identified in the content)"
                )
                types = []
            for mime in types:
                mime_url_pair.setdefault(mime, url)
                if mime in detected_types:
                    # experimental types (x- / x. prefix) also as variant without it, for the format lists
                    mime_url_pair.setdefault(re.sub(r"/[xX][-.]", "/", mime, count=1), url)
        return mime_url_pair

    def testCommunityFileFormatUsed(self, mime_url_pair):
        # FILE FORMAT CHECKS....
        agnostic_test_name = "testCommunityFileFormatUsed"
        test_status = False
        test_defined = False
        for test_id in self.metric_test_map[agnostic_test_name]:
            if self.isTestDefined(test_id):
                test_defined = True
                break
        # check if format is a scientific one:
        preferred_mimetype = None
        text_format_regex = r"(^text)[\/]|[\/\+](xml|text|json)"
        test_status = False
        if test_defined:  # the below code expects metric FsF-R1.3-02D-1 to be defined
            test_score = self.getTestConfigScore(self.metric_identifier + "-1")
            test_maturity = self.getTestConfigMaturity("FsF-R1.3-02D-1")
            if mime_url_pair:
                for mimetype, url in mime_url_pair.items():
                    data_file_output = DataFileFormatOutputInner()
                    preferance_reason = []
                    subject_area = []
                    if mimetype in self.fuji.SCIENCE_FILE_FORMATS:
                        self.setMetricTestResults("FsF-R1.3-02D-1c", 0, "pass")
                        if self.maturity < self.getTestConfigMaturity("FsF-R1.3-02D-1c"):
                            self.maturity = self.getTestConfigMaturity("FsF-R1.3-02D-1c")
                        if self.fuji.SCIENCE_FILE_FORMATS.get(mimetype) == "Generic":
                            subject_area.append("General")
                            preferance_reason.append("generic science format")
                        else:
                            subject_area.append(self.fuji.SCIENCE_FILE_FORMATS.get(mimetype))
                            preferance_reason.append("science format")
                        test_status = data_file_output.is_preferred_format = True

                    # check if long term format
                    if mimetype in self.fuji.LONG_TERM_FILE_FORMATS:
                        self.setMetricTestResults("FsF-R1.3-02D-1b", 0, "pass")
                        if self.maturity < self.getTestConfigMaturity("FsF-R1.3-02D-1b"):
                            self.maturity = self.getTestConfigMaturity("FsF-R1.3-02D-1b")
                        preferance_reason.append("long term format")
                        subject_area.append("General")
                        test_status = data_file_output.is_preferred_format = True
                    # check if open format
                    if mimetype in self.fuji.OPEN_FILE_FORMATS:
                        self.setMetricTestResults("FsF-R1.3-02D-1a", 0, "pass")
                        if self.maturity < self.getTestConfigMaturity("FsF-R1.3-02D-1a"):
                            self.maturity = self.getTestConfigMaturity("FsF-R1.3-02D-1a")
                        preferance_reason.append("open format")
                        subject_area.append("General")
                        test_status = data_file_output.is_preferred_format = True
                    # generic text/xml/json file check

                    if "html" not in mimetype and re.search(text_format_regex, mimetype):
                        self.setMetricTestResults("FsF-R1.3-02D-1a", 0, "pass")
                        self.setMetricTestResults("FsF-R1.3-02D-1b", 0, "pass")
                        self.setMetricTestResults("FsF-R1.3-02D-1c", 0, "fail")
                        self.maturity = self.getTestConfigMaturity("FsF-R1.3-02D-1b")
                        preferance_reason.extend(["long term format", "open format", "generic science format"])
                        subject_area.append("General")
                        test_status = data_file_output.is_preferred_format = True
                    if "html" in mimetype:
                        preferance_reason = []

                    if preferance_reason:
                        if not self.maturity:
                            self.maturity = test_maturity
                        preferred_mimetype = mimetype
                        self.logger.log(
                            self.fuji.LOG_SUCCESS,
                            f"{self.metric_identifier} : Could identify a file format commonly used by the scientific community -:"
                            + str(preferred_mimetype),
                        )
                    data_file_output.mime_type = mimetype
                    data_file_output.file_uri = url
                    data_file_output.preference_reason = list(set(preferance_reason))
                    data_file_output.subject_areas = list(set(subject_area))
                    self.data_file_list.append(data_file_output)
        if test_status:
            self.score.earned = test_score
            self.setMetricTestResults(test_id, test_score, "pass")
        return test_status

    def testFormatDocumented(self):
        """The documentation describes the data formats used.

        Returns:
            bool: True if the test was defined and passed. False otherwise.
        """
        agnostic_test_name = "testFormatDocumented"
        test_status = False
        test_defined = False
        for test_id in self.metric_test_map[agnostic_test_name]:
            if self.isTestDefined(test_id):
                test_defined = True
                break
        if test_defined:
            self.logger.warning(
                f"{self.metric_identifier} : Test for documentation abouut data formats is not implemented."
            )
        return test_status

    def testFormatOpen(self, mime_url_pair):
        """The data formats used are open.

        Args:
            mime_url_pair (dict): pairs of URL and detected MIME type for each file

        Returns:
            bool: True if the test was defined and passed. False otherwise.
        """
        agnostic_test_name = "testFormatOpen"
        test_status = False
        test_defined = False
        for test_id in self.metric_test_map[agnostic_test_name]:
            if self.isTestDefined(test_id):
                test_defined = True
                break
        if test_defined:
            self.logger.warning(f"{self.metric_identifier} : Test for openness of data formats is not implemented.")
        return test_status

    def testSchemaReference(self, mime_url_pair):
        """A reference to the schema is provided.

        Args:
            mime_url_pair (dict): pairs of URL and detected MIME type for each file

        Returns:
            bool: True if the test was defined and passed. False otherwise.
        """
        agnostic_test_name = "testSchemaReference"
        test_status = False
        test_defined = False
        for test_id in self.metric_test_map[agnostic_test_name]:
            if self.isTestDefined(test_id):
                test_defined = True
                break
        if test_defined:
            self.logger.warning(f"{self.metric_identifier} : Test for presence of schema reference is not implemented.")
        return test_status

    def testCompliesWithCommunityStandard(self, mime_url_pair):
        """The data complies with a recognised standard used by the CESSDA community (typically DDI/XML, RDF/XML, TURTLE, JSON-LD or SKOS).

        Args:
            mime_url_pair (dict): pairs of URL and detected MIME type for each file

        Returns:
            bool: True if the test was defined and passed. False otherwise.
        """
        agnostic_test_name = "testCompliesWithCommunityStandard"
        test_status = False
        test_defined = False
        for test_id in self.metric_test_map[agnostic_test_name]:
            if self.isTestDefined(test_id):
                test_defined = True
                break
        if test_defined:
            self.logger.warning(
                f"{self.metric_identifier} : Test for compliance with community standard is not implemented."
            )
        return test_status

    def testApiCompliance(self):
        """Where a public API is used to access the data content, it complies with the OpenAPI standard.

        Returns:
            bool: True if the test was defined and passed. False otherwise.
        """
        agnostic_test_name = "testApiCompliance"
        test_status = False
        test_defined = False
        for test_id in self.metric_test_map[agnostic_test_name]:
            if self.isTestDefined(test_id):
                test_defined = True
                break
        if test_defined:
            self.logger.warning(f"{self.metric_identifier} : Test for API compliance with OpenAPI is not implemented.")
        return test_status

    async def evaluate(self):
        self.result = DataFileFormat(
            id=self.metric_number, metric_identifier=self.metric_identifier, metric_name=self.metric_name
        )
        self.output = DataFileFormatOutput()
        mime_url_dict = self.setFileFormatDict()
        self.result.test_status = "fail"
        if self.testCommunityFileFormatUsed(mime_url_dict):
            self.result.test_status = "pass"
        if self.testFormatDocumented():
            self.result.test_status = "pass"
        if self.testFormatOpen(mime_url_dict):
            self.result.test_status = "pass"
        if self.testSchemaReference(mime_url_dict):
            self.result.test_status = "pass"
        if self.testCompliesWithCommunityStandard(mime_url_dict):
            self.result.test_status = "pass"
        if self.testApiCompliance():
            self.result.test_status = "pass"

        if not mime_url_dict:
            self.logger.warning(
                f"{self.metric_identifier} : Could not perform file format checks as data content identifier(s) unavailable/inaccesible"
            )

        self.output = self.data_file_list
        self.result.output = self.output
        self.result.metric_tests = self.metric_tests
        self.result.maturity = self.maturity
        self.result.score = self.score
        return self.result
