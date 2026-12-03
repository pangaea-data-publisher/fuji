# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

from fuji_server.helper.metadata_collector import MetaDataCollector, MetadataFormats


class MetaDataCollectorOpenGraph(MetaDataCollector):
    """
    A class to collect the Open Graph metadata from the data. This class is child class of MetadataCollector.

    ...

    Attributes
    ----------
    source_name : str
        Source name of metadata

    Methods
    --------
    parse_metadata()
        Method to parse the Open Graph metadata from the data.
    """

    source_name = None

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

    async def parse_metadata(self):
        """Parse the Open Graph metadata from the data

        Returns
        ------
        str
            a string of source name
        dict
            a dictionary of Open Graph metadata
        """
        self.content_type = "text/html"
        og_metadata = {}
        ext_meta = None
        if self.source_metadata:
            self.metadata_format = MetadataFormats.RDFA
            # self.logger.info('FsF-F2-01M : Trying to extract OpenGraph metadata from html page')
            self.source_name = self.getEnumSourceNames().OPENGRAPH_EMBEDDED
            properties = (
                self.source_metadata[0].get("properties") if isinstance(self.source_metadata[0], dict) else None
            )
            ext_meta = dict(properties) if properties else None
        if ext_meta is not None:
            for map_key, map_value in self.metadata_mapping.value.items():
                if ext_meta.get(map_value):
                    og_metadata[map_key] = ext_meta.get(map_value)
            if len(og_metadata) > 0:
                self.logger.info("FsF-F2-01M : Found OpenGraph metadata-: " + str(og_metadata.keys()))
                self.namespaces.append("http://ogp.me/ns#")
            # else:
            #    self.logger.info('FsF-F2-01M : Non-metadata OpenGraph properties -:'+str(ext_meta))
            # self.logger.info('FsF-F2-01M : Could not identify OpenGraph metadata')

        return self.source_name, og_metadata
