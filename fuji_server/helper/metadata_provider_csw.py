# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

from lxml import etree

from fuji_server.helper.metadata_provider import MetadataProvider
from fuji_server.helper.request_helper import AcceptTypes, RequestHelper


class OGCCSWMetadataProvider(MetadataProvider):
    """A metadata provider class that will provide metadata from OGCCSW"""

    csw_namespaces = {
        "csw": "http://www.opengis.net/cat/csw/2.0.2",
        "ogc": "http://www.opengis.net/ogc",
        "ows": "http://www.opengis.net/ows",
        "gmd": "http://www.isotc211.org/2005/gmd",
    }

    def getMetadata(self):
        # http://ws.pangaea.de/oai/provider?verb=GetRecord&metadataPrefix=oai_dc&identifier=oai:pangaea.de:doi:10.1594/PANGAEA.66871
        # The nature of a resource identifier is outside the scope of the OAI-PMH.
        # To facilitate access to the resource associated with harvested metadata, repositories should use an element in
        # #metadata records to establish a linkage between the record (and the identifier of its item) and the identifier
        # URL, URN, DOI, etc.) of the associated resource.
        # #The mandatory Dublin Core format provides the identifier element that should be used for this purpose
        return None

    async def getMetadataStandards(self):
        """Method to get the metadata schema from the OGCCSW namespaces

        Returns
        -------
        dict
            A dictionary of schemas in OGCCSW
        """
        csw_endpoint = self.endpoint.split("?")[0]
        csw_listmetadata_url = csw_endpoint + "?service=CSW&request=GetCapabilities"
        requestHelper = RequestHelper(url=csw_listmetadata_url, logInst=self.logger)
        requestHelper.setAcceptType(AcceptTypes.xml)
        await requestHelper.content_negotiate(self.metric_id)
        response = requestHelper.response
        schemas = {}
        if response.status == 200 and response.content:
            try:
                root = etree.fromstring(response.content)
                metadata_nodes = root.xpath(
                    '//ows:Parameter[@name="outputSchema"]/ows:Value', namespaces=OGCCSWMetadataProvider.csw_namespaces
                )
                for node in metadata_nodes:
                    if node.text:
                        if node.text not in self.namespaces:
                            self.namespaces.append(str(node.text))
                            schemas[str(node.text)] = str(node.text)
            except Exception as e:
                self.logger.info(
                    f"{self.metric_id} : Could not parse XML response retrieved from OGC CSW endpoint -: {e}"
                )
        else:
            self.logger.info(
                f"{self.metric_id} : No response from OGC CSW endpoint -: {csw_endpoint}, status -: {response.status}"
            )

        return schemas

    def getNamespaces(self):
        return self.namespaces
