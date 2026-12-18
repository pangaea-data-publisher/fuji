# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import feedparser

from fuji_server.helper.metadata_collector import MetaDataCollector, MetadataFormats
from fuji_server.helper.mime_helper import content_type_family
from fuji_server.helper.request_helper import AcceptTypes


class MetaDataCollectorOreAtom(MetaDataCollector):
    """
    A class to collect the Object Reuse and Exchange (ORE) Atom metadata from the data. This class is child class of MetadataCollector.

    ...

    Attributes
    ----------
    source_name : str
        Source name of metadata
    target_url : str
        Target URL of the metadata

    Methods
    --------
    parse_metadata()
        Method to retrieve and parse the ORE Atom metadata.
    """

    def __init__(self, loggerinst, target_url):
        """
        Parameters
        ----------
        loggerinst : logging.Logger
            Logger instance
        target_url : str
            Target URL
        """
        super().__init__(logger=loggerinst)
        self.target_url = target_url
        self.source_name = None
        self.accept_type = AcceptTypes.atom

    async def parse_metadata(self):
        """Retrieve (via RequestHelper) and parse the ORE Atom metadata

        Returns
        ------
        str
            a string of source name
        dict
            a dictionary of ORE Atom metadata
        """
        ore_metadata = {}
        if not self.target_url:
            self.logger.info("FsF-F2-01M : Could not identify OAI ORE metadata")
            return self.source_name, ore_metadata
        self.source_name = self.getEnumSourceNames().OAI_ORE
        self.metadata_format = MetadataFormats.XML
        response = await self.request(self.target_url)
        if response is None:
            return self.source_name, ore_metadata
        # feedparser accepts nearly everything (also HTML pages): only XML is parsed
        content_type = self.parsing_content_type()
        if content_type_family(content_type) != "xml":
            self.logger.info(
                f"FsF-F2-01M : Expected OAI ORE (Atom XML) but received -: {content_type}, {self.target_url}"
            )
            return self.source_name, ore_metadata
        try:
            # feedparser only parses the retrieved content (feedparser.parse(url) would download without timeout)
            feed = feedparser.parse(response.content)
            entries = feed.get("entries") if feed else None
            if entries and len(entries) == 1:
                entry = entries[0]
                ore_metadata["title"] = entry.get("title")
                ore_metadata["creator"] = entry.get("author")
                ore_metadata["publisher"] = entry.get("source")
                ore_metadata["publication_date"] = entry.get("published")
                if entry.get("source"):
                    ore_metadata["publisher"] = entry.get("source").get("author")
                ore_metadata["object_identifier"] = [entry.get("id")]
                pid = entry.get("link")
                if pid:
                    ore_metadata["object_identifier"].append(pid)
                    if pid != self.target_url:
                        # keep it a list like everywhere else
                        ore_metadata["object_identifier"] = [pid]
                if entry.get("links"):
                    ore_metadata["object_content_identifier"] = []
                    for link in entry.get("links"):
                        if "ore/terms/aggregates" in str(link.get("rel")):
                            ore_metadata["object_content_identifier"].append(
                                {
                                    "url": str(link.get("href")),
                                    "type": str(link.get("type")),
                                    "size": str(link.get("length")),
                                }
                            )
        except Exception as err:
            self.logger.warning(f"FsF-F2-01M : Failed to parse OAI ORE XML -: {err}")
        return self.source_name, ore_metadata
