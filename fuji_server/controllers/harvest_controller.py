# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import connexion

from fuji_server.controllers.fair_check import FAIRCheck
from fuji_server.models.harvest_results import HarvestResults
from fuji_server.models.harvest_results_metadata import HarvestResultsMetadata


async def harvest_by_id(body=None):
    """harvest_by_id

    Harvest metadata of a data object based on its identifier # noqa: E501

    :param body:
    :type body: dict | bytes

    :rtype: HarvestResults
    """
    if connexion.request.content_type == "application/json":
        identifier = body.get("object_identifier")
        auth_token = body.get("auth_token")
        auth_token_type = body.get("auth_token_type")
        ft = FAIRCheck(
            uid=identifier,
            test_debug=False,
            metadata_service_url=None,
            metadata_service_type=None,
            use_datacite=False,
            oaipmh_endpoint=None,
        )

        # dataset level authentication
        if auth_token:
            ft.set_auth_token(auth_token, auth_token_type)
        # same harvesting as /evaluate; formerly coroutines were called without await (nothing was
        # harvested) and the repeated PID check called methods FAIRCheck does not have
        with ft.request_context():
            await ft.harvest_all_metadata()
            ft.set_harvested_metadata()
            if ft.repeat_pid_check:
                await ft.retrieve_metadata_external(ft.pid_url, repeat_mode=True)
                ft.set_harvested_metadata()
                ft.clean_metadata()

        harvest_result = []
        for metadata in ft.metadata_unmerged:
            harvest_result.append(
                HarvestResultsMetadata(
                    metadata.get("offering_method"),
                    metadata.get("url"),
                    metadata.get("format"),
                    metadata.get("schema"),
                    metadata.get("namespaces"),
                    metadata.get("metadata"),
                )
            )
        # a dict like /evaluate: the model object itself is not JSON serialisable (formerly HTTP 500)
        return HarvestResults(identifier, harvest_result).to_dict(), 200, {"content-type": "application/json"}
    return "", 400, {"content-type": "application/json"}
