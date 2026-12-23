# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import asyncio
import datetime

import connexion

from fuji_server.controllers.fair_check import FAIRCheck
from fuji_server.helper.identifier_helper import IdentifierHelper
from fuji_server.helper.preprocessor import Preprocessor
from fuji_server.helper.results_exporter import FAIRResultsMapper
from fuji_server.models.fair_results import FAIRResults
from fuji_server.models.harvest_results_metadata import HarvestResultsMetadata


def _utc_timestamp():
    """RFC 3339 timestamp as specified in openapi3, in UTC (formerly local time marked as UTC)"""
    return datetime.datetime.now(datetime.UTC).replace(microsecond=0, tzinfo=None).isoformat() + "Z"


async def assess_by_id(body):
    """assess_by_id

    Evaluate FAIRness of a data object based on its identifier # noqa: E501

    :param body:
    :type body: dict | bytes

    :rtype: FAIRResults
    """

    # Request POST BODY has to be JSON
    if connexion.request.content_type == "application/json":
        # The client has to send this HTTP header (Allow-Remote-Logging:True) explicitely to enable remote logging
        # Useful for e.g. web clients..
        # header values are strings, "False" would be truthy
        allow_remote_logging = str(connexion.request.headers.get("Allow-Remote-Logging", "")).strip().lower() == "true"
        identifier = body.get("object_identifier")
        if not identifier:
            return "", 400, {"content-type": "application/json"}
        debug = body.get("test_debug")
        metadata_service_endpoint = body.get("metadata_service_endpoint")
        oaipmh_endpoint = body.get("oaipmh_endpoint")
        metadata_service_type = body.get("metadata_service_type")
        usedatacite = body.get("use_datacite")
        usegithub = body.get("use_github")
        metric_version = body.get("metric_version")
        auth_token = body.get("auth_token")
        auth_token_type = body.get("auth_token_type")
        use_headless_browser = body.get("use_headless", False)
        logger = Preprocessor.logger
        # updating re3data, synchronous HTTP requests: run in a thread to not block the event loop
        await asyncio.to_thread(Preprocessor.retrieve_datacite_re3repos)

        logger.info("Assessment target: %s, metric version: %s", identifier, metric_version)
        starttimestmp = _utc_timestamp()
        ft = FAIRCheck(
            uid=identifier,
            test_debug=debug,
            metadata_service_url=metadata_service_endpoint,
            metadata_service_type=metadata_service_type,
            use_datacite=usedatacite,
            use_github=usegithub,
            oaipmh_endpoint=oaipmh_endpoint,
            metric_version=metric_version,
            use_headless_browser=use_headless_browser,
        )
        # dataset level authentication
        if auth_token:
            ft.set_auth_token(auth_token, auth_token_type)
        # set target for remote logging
        ft.enable_remote_logging(allow_remote_logging)
        logger.info("F-UJI Version: %s, starting harvesting", ft.FUJI_VERSION)
        # per assessment request cache, route log and auth token hosts for all RequestHelper calls;
        # without it nothing is cached and the auth token is not passed to the collectors
        with ft.request_context():
            await ft.harvest_all_metadata()
            ft.set_harvested_metadata()
            if ft.repeat_pid_check:
                await ft.retrieve_metadata_external(ft.pid_url, repeat_mode=True)
                ft.set_harvested_metadata()
                ft.clean_metadata()
            await ft.harvest_re3_data()
            # synchronous GitHub API requests, run in a thread (the request context is copied)
            await asyncio.to_thread(ft.harvest_github)

            # MAIN FAIR Assessment
            results = await ft.assess()

        assessment_status = ft.get_assessment_status()  # logs a warning, therefore before the messages are read
        debug_messages = ft.get_log_messages_dict()
        summary = ft.get_assessment_summary(results)
        for res_k, res_v in enumerate(results):
            if ft.isDebug:
                debug_list = debug_messages.get(res_v["metric_identifier"])
                if debug_list is not None:
                    results[res_k]["test_debug"] = debug_messages.get(res_v["metric_identifier"])
                else:
                    results[res_k]["test_debug"] = ["INFO: No debug messages received"]
            else:
                results[res_k]["test_debug"] = ["INFO: Debugging disabled"]
        if len(ft.logger.handlers) > 1:
            ft.logger.handlers = [ft.logger.handlers[-1]]
        endtimestmp = _utc_timestamp()
        metric_spec = ft.metric_helper.metric_specification
        metric_version = ft.metric_helper.metric_version
        resolved_url = ft.landing_url
        if not resolved_url:
            resolved_url = "not defined"
        totalmetrics = len(results)
        request = body
        if ft.pid_url:
            idhelper = IdentifierHelper(ft.pid_url)
            request["normalized_object_identifier"] = idhelper.get_normalized_id()
        results.sort(key=lambda d: d["id"])  # sort results by metric ID
        #### metadata summary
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
        ###
        final_response = FAIRResults(
            request=request,
            start_timestamp=starttimestmp,
            end_timestamp=endtimestmp,
            software_version=ft.FUJI_VERSION,
            test_id=ft.test_id,
            metric_version=metric_version,
            metric_specification=metric_spec,
            total_metrics=totalmetrics,
            results=results,
            summary=summary,
            resolved_url=resolved_url,
            harvested_metadata=harvest_result,
            assessment_status=assessment_status,
        )
        # first media type of the Accept header without parameters, missing header: */*
        accept_header = (connexion.request.headers.get("Accept") or "*/*").split(",")[0].split(";")[0].strip()
        logger.debug("Accept header: %s", accept_header)
        # RDF
        rdf_mimes = FAIRResultsMapper.allowed_serialisations
        if accept_header in rdf_mimes:
            rdf_mapper = FAIRResultsMapper(final_response)
            rdf = rdf_mapper.getQualityVocabularyRDF(accept_header)
            return rdf, 200, {"content-type": accept_header}
        # Standard JSON
        elif accept_header in ["application/json", "*/*"]:
            return final_response.to_dict(), 200, {"content-type": "application/json"}
        else:
            return "", 400, {"content-type": "application/json"}
    else:
        return "", 400, {"content-type": "application/json"}
