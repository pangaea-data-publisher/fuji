# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import json

import jmespath

from fuji_server.helper.coverage_helper import CoverageHelper
from fuji_server.helper.metadata_collector import MetaDataCollector, MetadataFormats, MetadataSources
from fuji_server.helper.request_helper import AcceptTypes


class MetaDataCollectorDatacite(MetaDataCollector):
    """
    A class to collect Datacite metadata. This class is child class of MetadataCollector.
    Several metadata are excluded from the collection, those are 'creator', 'license',
    'related_resources', and 'access_level'.

    ...

    Attributes
    ----------
    exclude_conversion : list
        List of string to store the excluded metadata
    pid_url : str
        URL of PID

    Methods
    --------
    parse_metadata()
        Method to parse Datacite metadata from the data
    """

    exclude_conversion: list[str]

    def __init__(self, mapping, pid_url=None, loggerinst=None):
        """
        Parameters
        ----------
        mapping: Mapper
            Mapper to metedata sources
        pid_url : str, optional
            URL of PID
        loggerinst : logging.logger, optional
            Logger instance
        """
        super().__init__(logger=loggerinst, mapping=mapping)
        self.pid_url = pid_url
        self.exclude_conversion = [
            "creator",
            "license",
            "related_resources",
            "access_level",
            "object_content_identifier",
            "keywords",
            "object_identifier",
            "coverage_spatial",
            "coverage_temporal",
        ]
        self.accept_type = AcceptTypes.datacite_json

    def parse_datacite_json(self, response):
        """DataCite JSON of the response as dict, None if the response is no JSON object."""
        try:
            ext_meta = json.loads(response.content)
        except ValueError as e:  # JSONDecodeError and UnicodeDecodeError
            # e.g. the DOI resolver answered with the HTML landing page instead of DataCite JSON
            self.logger.info(
                f"FsF-F2-01M : Expected DataCite JSON but received -: {response.content_type}, {self.pid_url} ({e})"
            )
            return None
        if not isinstance(ext_meta, dict):
            self.logger.info(f"FsF-F2-01M : Expected a DataCite JSON object but received -: {type(ext_meta).__name__}")
            return None
        self.metadata_format = MetadataFormats.JSON
        return ext_meta

    async def parse_metadata(self):
        """Parse the Datacite metadata from the data

        Returns
        ------
        str
            string of source name
        list
            a list of strings of Datacite metadata exclude 'creator', 'license', 'related_resources', 'access_level'
        """
        source_name = None
        dcite_metadata = {}
        if self.pid_url:
            self.logger.info("FsF-F2-01M : Trying to retrieve datacite metadata")
            # the RequestHelper only sends the auth token to allowed hosts (e.g. not to doi.org)
            response = await self.request(self.pid_url)
            ext_meta = self.parse_datacite_json(response) if response else None
            if ext_meta:
                try:
                    # DataCite JSON: content negotiation adds "agency"; plain kernel-4 JSON carries schemaVersion
                    if ext_meta.get("agency") or str(ext_meta.get("schemaVersion", "")).startswith(
                        "http://datacite.org/schema/kernel-4"
                    ):
                        dcite_metadata = jmespath.search(self.metadata_mapping.value, ext_meta)
                    if dcite_metadata:
                        if isinstance(dcite_metadata.get("object_identifier"), list):
                            dcite_metadata["object_identifier"] = (
                                list(dict.fromkeys(dcite_metadata["object_identifier"])) or None
                            )
                        self.setLinkedNamespaces(str(ext_meta))
                        self.namespaces.append("http://datacite.org/schema/")
                        source_name = MetadataSources.DATACITE_JSON_NEGOTIATED
                        if dcite_metadata.get("creator") is None:
                            first = dcite_metadata.get("creator_first")
                            last = dcite_metadata.get("creator_last")
                            # default type of creator is []
                            if isinstance(first, list) and isinstance(last, list):
                                if len(first) == len(last):
                                    names = [f"{i} {j}" for i, j in zip(first, last, strict=True)]
                                    dcite_metadata["creator"] = names

                        # coverage in the harmonised format of the CoverageHelper
                        spatial = []
                        for geo in dcite_metadata.get("coverage_spatial") or []:
                            if isinstance(geo, dict):
                                coords = None
                                for kind in ("box", "point", "polygon"):
                                    if geo.get(kind):
                                        coords = CoverageHelper.spatial_from_dict(geo[kind])
                                        if coords:
                                            break
                                entry = CoverageHelper.spatial_entry(coords, geo.get("name"))
                                if entry:
                                    spatial.append(entry)
                        dcite_metadata["coverage_spatial"] = spatial or None
                        temporal = []
                        for period in dcite_metadata.get("coverage_temporal") or []:
                            if isinstance(period, dict) and period.get("dates"):
                                entry = CoverageHelper.parse_temporal_text(period["dates"], period.get("name"))
                                if entry:
                                    temporal.append(entry)
                        dcite_metadata["coverage_temporal"] = temporal or None

                        if dcite_metadata.get("related_resources"):
                            self.logger.info(
                                "FsF-I3-01M : {} related resource(s) extracted from -: {}".format(
                                    len(dcite_metadata["related_resources"]), source_name.name
                                )
                            )
                            temp_rels = []
                            for r in dcite_metadata["related_resources"]:
                                if r.get("scheme_uri"):
                                    self.namespaces.append(r.get("scheme_uri"))
                                filtered = {k: v for k, v in r.items() if v is not None}
                                temp_rels.append(filtered)
                            dcite_metadata["related_resources"] = temp_rels
                        else:
                            self.logger.info("FsF-I3-01M : No related resource(s) found in Datacite metadata")

                        # convert all values (list type) into string except 'creator','license','related_resources'
                        for key, value in dcite_metadata.items():
                            if key not in self.exclude_conversion and isinstance(value, list):
                                flat = ", ".join(map(str, value))
                                dcite_metadata[key] = flat
                except Exception as e:
                    self.logger.warning(f"FsF-F2-01M : Failed to extract Datacite JSON -: {e}")
                    # self.logger.exception('Failed to extract Datacite JSON -: {}'.format(e))
        else:
            self.logger.warning("FsF-F2-01M : Skipped Datacite metadata retrieval, no PID URL detected")

        return source_name, dcite_metadata
