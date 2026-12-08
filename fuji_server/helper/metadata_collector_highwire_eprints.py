# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import re
import warnings

from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

from fuji_server.helper.metadata_collector import MetaDataCollector, MetadataFormats
from fuji_server.helper.metadata_mapper import Mapper

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)


class MetaDataCollectorHighwireEprints(MetaDataCollector):
    """
    A class to collect Highwire and eprints metadata embedded in HTML meta tags.
    This class is child class of MetadataCollector.

    ...

    Methods
    --------
    parse_metadata()
        Method to parse Highwire and eprints metadata from the HTML page.

    """

    def __init__(self, sourcemetadata, loggerinst):
        """
        Parameters
        ----------
        sourcemetadata : str
            HTML of the landing page
        loggerinst : logging.Logger
            Logger instance
        """
        super().__init__(logger=loggerinst, sourcemetadata=sourcemetadata)
        self.content_type = "text/html"

    def parse_metadata(self):
        """Parse the Highwire and eprints metadata from the HTML page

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
            metasoup = BeautifulSoup(self.source_metadata, "lxml")
            meta_hw_soupresult = metasoup.find_all(
                "meta", attrs={"name": re.compile(r"(eprints\.|citation_)([A-Z_a-z]+)")}
            )
            flipped_hw = Mapper.flip_dict(Mapper.HIGHWIRE_MAPPING.value)
            # merge the eprints mapping into the lookup (update(flipped_eprints=...) only added one key "flipped_eprints")
            flipped_hw.update(Mapper.flip_dict(Mapper.EPRINTS_MAPPING.value))
            for meta_tag in meta_hw_soupresult:
                hw_name_parts = str(meta_tag["name"]).split(".")
                if len(hw_name_parts) == 1:
                    elem_name = hw_name_parts[0]
                    if "https://www.highwirepress.com/terms/" not in self.namespaces:
                        self.namespaces.append("https://www.highwirepress.com/terms/")
                elif len(hw_name_parts) == 2:
                    elem_name = hw_name_parts[1]
                    if "http://purl.org/eprint/terms/" not in self.namespaces:
                        self.namespaces.append("http://purl.org/eprint/terms/")
                else:
                    elem_name = None
                if elem_name in flipped_hw:
                    value = None
                    elem = flipped_hw.get(elem_name)
                    if isinstance(elem, tuple):
                        # (element, fixed value) or (element,)
                        elem, value = elem[0], (elem[1] if len(elem) > 1 else None)
                    if not value:
                        value = meta_tag.get("content")
                    if elem == "related_resources" and value:
                        value = {"related_resource": value, "relation_type": "isRelatedTo"}
                    if not hw_core_metadata.get(elem):
                        if elem == "related_resources":
                            hw_core_metadata[elem] = [value]
                        else:
                            hw_core_metadata[elem] = value
                    else:
                        if isinstance(hw_core_metadata.get(elem), list):
                            hw_core_metadata[elem].append(value)
                        else:
                            # list.append() returns None - the former one-liner replaced the value by None
                            hw_core_metadata[elem] = [hw_core_metadata[elem], value]

        return source, hw_core_metadata
