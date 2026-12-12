# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import re
import warnings

# from fuji_server.helper.request_helper import AcceptTypes, RequestHelper
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

from fuji_server.helper.metadata_collector import MetaDataCollector, MetadataFormats
from fuji_server.helper.metadata_mapper import Mapper

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)


class MetaDataCollectorHighwireEprints(MetaDataCollector):
    """
    A class to collect Highwire and eprints metadata. This class is child class of MetadataCollector.

    ...

    Methods
    --------
    parse_metadata()
        Method to parse Dublin Core metadata from the data.

    """

    def __init__(self, sourcemetadata, loggerinst):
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
        super().__init__(logger=loggerinst, sourcemetadata=sourcemetadata)

    def parse_metadata(self):
        """Parse the Dublin Core metadata from the data

        Returns
        ------
        str
            a string of source name
        dict
            a dictionary of Highwire or eprints metadata
        """
        hw_core_metadata = {}
        source = self.getEnumSourceNames().HIGHWIRE_EPRINTS_EMBEDDED
        if self.source_metadata is not None:
            self.metadata_format = MetadataFormats.HTML
            self.content_type = "text/html"
            metasoup = BeautifulSoup(self.source_metadata, "lxml")
            meta_hw_soupresult = metasoup.find_all(
                "meta", attrs={"name": re.compile(r"(eprints\.|citation_)([A-Z_a-z]+)")}
            )
            flipped_hw = Mapper.flip_dict(Mapper.HIGHWIRE_MAPPING.value)
            flipped_hw.update(Mapper.flip_dict(Mapper.EPRINTS_MAPPING.value))
            for meta_tag in meta_hw_soupresult:
                hw_name_parts = str(meta_tag["name"]).split(".")
                if len(hw_name_parts) == 1:
                    elem_name = hw_name_parts[0]
                    if "https://www.highwirepress.com/terms/" not in self.namespaces:
                        self.namespaces.append("https://www.highwirepress.com/terms/")
                elif len(hw_name_parts) == 2:
                    elem_name = hw_name_parts[1]
                    # metadata_standards.yaml: eprints-meta-tags
                    if "https://github.com/eprints/metatags" not in self.namespaces:
                        self.namespaces.append("https://github.com/eprints/metatags")
                else:
                    elem_name = None
                if elem_name in flipped_hw:
                    value = None
                    elem = flipped_hw.get(elem_name)
                    if isinstance(elem, tuple):
                        try:
                            value = elem[1]
                            elem = elem[0]
                        except:
                            elem = elem[0]
                            pass
                    if elem == "object_content_identifier":
                        # the mapping tuple carries the MIME type, the tag content is the URL
                        value = {"url": meta_tag.get("content"), "type": value} if meta_tag.get("content") else None
                    if not value:
                        value = meta_tag.get("content")
                    if elem == "related_resources" and value:
                        value = {"related_resource": value, "relation_type": "isRelatedTo"}
                    if not hw_core_metadata.get(elem):
                        if elem in ("related_resources", "object_content_identifier"):
                            hw_core_metadata[elem] = [value]
                        else:
                            hw_core_metadata[elem] = value
                    else:
                        if isinstance(hw_core_metadata.get(elem), list):
                            hw_core_metadata[elem].append(value)
                        else:
                            hw_core_metadata[elem] = [hw_core_metadata[elem], value]

        return source, hw_core_metadata
