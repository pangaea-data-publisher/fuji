# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import re
import warnings

# from fuji_server.helper.request_helper import AcceptTypes, RequestHelper
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

from fuji_server.helper.coverage_helper import CoverageHelper
from fuji_server.helper.metadata_collector import MetaDataCollector, MetadataFormats, MetadataSources
from fuji_server.helper.metadata_mapper import Mapper

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)


class MetaDataCollectorDublinCore(MetaDataCollector):
    """
    A class to collect Dublin Core metadata. This class is child class of MetadataCollector.

    ...

    Methods
    --------
    parse_metadata()
        Method to parse Dublin Core metadata from the data.

    """

    def __init__(self, sourcemetadata, mapping, loggerinst):
        """
        Parameters
        ----------
        sourcemetadata : str
            Source of metadata
        mapping : Mapper
            Mapper to metedata sources
        loggerinst : logging.Logger
            Logger instance
        target_url : str
            Target URL
        """
        super().__init__(logger=loggerinst, mapping=mapping, sourcemetadata=sourcemetadata)

    def parse_coverage(self, coverage, type, scheme=None):
        """Parse a DC coverage value: DCSV encoded DCMI Box/Point/Period
        (https://www.dublincore.org/specifications/dublin-core/dcmi-dcsv/), WKT, an ISO 8601 interval or plain text.

        type: 'spatial', 'temporal' or a DCMI class (Box, Point, Location, Period, PeriodOfTime);
        scheme: the meta tag's scheme attribute (e.g. 'DCTERMS.Box'), which takes precedence.

        Returns
        -------
        dict
            {"type": "spatial" | "temporal" | None, "entry": coverage entry in the format of the CoverageHelper}
        """
        type = str(type).split(".")[-1]  # DCT.Period
        scheme_name = str(scheme or "").split(".")[-1]
        kind = None
        if scheme_name in ["Point", "Box"] or type in ["spatial", "Point", "Box", "Location"]:
            kind = "spatial"
        if scheme_name in ["Period", "PeriodOfTime", "W3CDTF"] or type in ["temporal", "Period", "PeriodOfTime"]:
            kind = "temporal"
        cov = {"type": kind, "entry": None}
        try:
            # the DCSV components decide if the scheme is missing or wrong
            dcsv = CoverageHelper(coverage, kind).parse_dcsv()
            if dcsv and dcsv.get("type"):
                cov = {"type": dcsv["type"], "entry": dcsv.get("entry")}
            elif kind == "temporal":
                cov["entry"] = CoverageHelper.parse_temporal_text(coverage)
            elif kind == "spatial":
                cov["entry"] = CoverageHelper.parse_spatial_text(coverage)
            else:
                # dc:coverage without further information: a period if it looks like one, otherwise a place
                temporal = CoverageHelper.parse_temporal_text(coverage)
                if temporal and ("start" in temporal or "end" in temporal):
                    cov = {"type": "temporal", "entry": temporal}
                else:
                    cov = {"type": "spatial", "entry": CoverageHelper.parse_spatial_text(coverage)}
        except Exception as e:
            self.logger.info(f"FsF-I3-01M : Parsing error, failed to parse Dublin Core coverage -: {e}")
        return cov

    def parse_metadata(self):
        """Parse the Dublin Core metadata from the data

        Returns
        ------
        str
            a string of source name
        dict
            a dictionary of Dublin Core metadata
        """
        dc_core_metadata = {}
        dc_core_base_props = [
            "contributor",
            "coverage",
            "spatial",
            "temporal",
            "creator",
            "date",
            "issued",
            "description",
            "format",
            "extent",
            "identifier",
            "language",
            "publisher",
            "relation",
            "rights",
            "source",
            "subject",
            "title",
            "type",
        ]
        source = None
        if self.source_metadata is not None:
            try:
                self.metadata_format = MetadataFormats.XHTML
                # self.logger.info('FsF-F2-01M : Trying to extract DublinCore metadata from html page')
                # get core metadat from dublin core meta tags:
                # < meta name = "DCTERMS.element" content = "Value" / >
                # meta_dc_matches = re.findall('<meta\s+([^\>]*)name=\"(DC|DCTERMS)?\.([a-z]+)\"(.*?)content=\"(.*?)\"',self.landing_html)
                # exp = '<\s*meta\s*([^\>]*)name\s*=\s*\"(DC|DCTERMS)?\.([A-Za-z]+)(\.[A-Za-z]+)?\"(.*?)content\s*=\s*\"(.*?)\"'
                meta_dc_matches = []
                self.content_type = "text/html"
                try:
                    metasoup = BeautifulSoup(self.source_metadata, "lxml")
                    meta_dc_soupresult = metasoup.find_all(
                        "meta", attrs={"name": re.compile(r"(DC|dc|DCTERMS|dcterms)\.([A-Za-z]+)")}
                    )
                    if len(meta_dc_soupresult) <= 0:
                        meta_dc_soupresult = metasoup.find_all(
                            # unprefixed names only ("title"), not "eprints.title" or "citation_title"
                            "meta",
                            attrs={"name": re.compile(r"^(" + "|".join(dc_core_base_props) + ")$")},
                        )
                    for meta_tag in meta_dc_soupresult:
                        dc_name_parts = str(meta_tag["name"]).split(".")
                        if len(dc_name_parts) == 1 and dc_name_parts[0] in dc_core_base_props:
                            dc_name_parts = ["dc", dc_name_parts[0]]
                        if len(dc_name_parts) > 1:
                            dc_t = None
                            if len(dc_name_parts) == 3:
                                dc_t = dc_name_parts[2]
                            meta_dc_matches.append(
                                [dc_name_parts[1], dc_t, meta_tag.get("content"), meta_tag.get("scheme")]
                            )
                    # meta_dc_matches = re.findall(exp, self.source_metadata)
                except Exception as e:
                    self.logger.info(f"FsF-I3-01M : Parsing error, failed to extract Dublin Core -: {e}")

                if len(meta_dc_matches) > 0:
                    self.namespaces.append("http://purl.org/dc/elements/1.1/")
                    # source = self.getEnumSourceNames().DUBLINCORE_EMBEDDED
                    source = MetadataSources.DUBLINCORE_EMBEDDED
                    dcterms = []
                    for dcitems in self.metadata_mapping.value.values():
                        if isinstance(dcitems, list):
                            for dcitem in dcitems:
                                dcterms.append(str(dcitem).lower())
                            # dcterms.extend(dcitems)
                        else:
                            dcterms.append(str(dcitems).lower())
                    for dc_meta in meta_dc_matches:
                        try:
                            # dc_meta --> ('', 'DC', 'creator', ' ', 'Hillenbrand, Claus-Dieter')
                            # key
                            k = str(dc_meta[0])  # 2
                            # type
                            t = dc_meta[1]  # 3
                            # value
                            v = dc_meta[2]  # 5
                            # ccheme
                            # s = dc_meta[3]
                            if k.lower() == "date":
                                if t == "dateAccepted":
                                    dc_core_metadata["accepted_date"] = v
                                elif t == "dateSubmitted":
                                    dc_core_metadata["submitted_date"] = v

                            # if self.isDebug:
                            #   self.logger.info('FsF-F2-01M: DublinCore metadata element, %s = %s , ' % (k, v)
                            if k.lower() in dcterms:
                                # self.logger.info('FsF-F2-01M: DublinCore metadata element, %s = %s , ' % (k, v))
                                try:
                                    elem = next(
                                        key
                                        for (key, value) in Mapper.DC_MAPPING.value.items()
                                        if k.lower() in str(value).lower()
                                    )  # fuji ref fields
                                except Exception:
                                    # nothing found so just continue
                                    pass
                                if elem in ["coverage_spatial", "coverage_temporal"]:
                                    try:
                                        coverage_type = (t or None) if k.lower() == "coverage" else k
                                        coverage_info = self.parse_coverage(v, coverage_type, dc_meta[3])
                                        elem = (
                                            "coverage_temporal"
                                            if coverage_info.get("type") == "temporal"
                                            else "coverage_spatial"
                                        )
                                        v = [coverage_info["entry"]] if coverage_info.get("entry") else None
                                    except Exception as e:
                                        self.logger.info(
                                            f"FsF-I3-01M : Parsing error, failed to extract Dublin Core coverage info -: {e}"
                                        )
                                        pass
                                if elem == "related_resources":
                                    # dc_core_metadata['related_resources'] = []
                                    # tuple of type and relation
                                    # Mapping see: https://www.w3.org/TR/prov-dc/
                                    # qualifiers, subproperties (t):
                                    # https://www.dublincore.org/specifications/dublin-core/dcmes-qualifiers/
                                    # https://www.dublincore.org/specifications/dublin-core/dcq-html/
                                    # PROV-DC: only dcterms:source maps to prov:wasDerivedFrom;
                                    # references, isPartOf, hasPart, ... keep their own relation type
                                    if k == "source":
                                        t = "wasDerivedFrom"
                                    elif k == "relation":
                                        if t in [None, ""]:
                                            t = "isRelatedTo"
                                    else:
                                        t = k
                                    v = [{"related_resource": v, "relation_type": t}]  # must be a list of dict
                                    # v = dict(related_resource=v, relation_type=t)
                                if v:
                                    if elem in dc_core_metadata:
                                        if isinstance(dc_core_metadata[elem], list):
                                            if isinstance(v, list):
                                                dc_core_metadata[elem].extend(v)
                                            else:
                                                dc_core_metadata[elem].append(v)
                                        else:
                                            temp_list = []
                                            temp_list.append(dc_core_metadata[elem])
                                            temp_list.append(v)
                                            dc_core_metadata[elem] = temp_list
                                    else:
                                        dc_core_metadata[elem] = v
                        except Exception as e:
                            self.logger.info(f"FsF-I3-01M : Parsing error, failed to parse Dublin Core property -: {e}")
                    if dc_core_metadata.get("related_resources"):
                        count = len([d for d in dc_core_metadata.get("related_resources") if d.get("related_resource")])
                        self.logger.info(
                            "FsF-I3-01M : number of related resource(s) extracted from Dublin Core -: {} from {}".format(
                                count, source.name
                            )
                        )
                    else:
                        self.logger.info("FsF-I3-01M : No related resource(s) found in Dublin Core metadata")
                    # process string-based file format
                    # https://www.dublincore.org/specifications/dublin-core/dcmi-dcsv/
                    """if dc_core_metadata.get('file_format_only'):
                        format_str = dc_core_metadata.get('file_format_only')
                        if isinstance(format_str, str):
                            format_str = re.split(';|,', format_str)[0].strip(
                            )  # assume first value as media type #TODO use regex to extract mimetype
                            dc_core_metadata['file_format_only'] = format_str"""
            except Exception as e:
                self.logger.exception(f"Failed to extract Dublin Core - {e}")
        return source, dc_core_metadata
