#!/usr/bin/env python3

# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import argparse
import configparser
import logging
import os
from pathlib import Path

import uvicorn

from fuji_server import __version__
from fuji_server.app import create_app
from fuji_server.helper.linked_vocab_helper import LinkedVocabHelper
from fuji_server.helper.preprocessor import Preprocessor

# --- Logging setup ---
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)


def log_startup_summary(preproc, config, linked_vocab_index):
    """What the server works with: reference lists (with their source) and the main settings."""
    standards = preproc.get_metadata_standards() or {}
    standard_uris = sum(
        1
        for standard in standards.values()
        for identifier in standard.get("identifier") or []
        if identifier.get("type") in ("namespace", "schema")
    )
    registries = sorted({p.stem.replace("_ontologies", "") for p in LinkedVocabHelper.linked_vocabs_dir.glob("*.json")})
    metric_versions = sorted(
        p.stem.replace("metrics_v", "") for p in Path(str(preproc.METRIC_YML_PATH)).glob("metrics_v*.yaml")
    )
    service = config["SERVICE"]
    logger.info("F-UJI version: %s", __version__)
    logger.info("SPDX licences: %s (%s)", preproc.get_total_licenses(), preproc.licenses_source)
    logger.info(
        "re3data repositories (DataCite clients): %s (%s)",
        len(preproc.getRE3repositories() or {}),
        preproc.re3repositories_source,
    )
    logger.info(
        "Metadata standards: %s with %s namespace/schema URIs, secondary evidence counted: %s",
        len(standards),
        standard_uris,
        preproc.metadata_standards_secondary_evidence,
    )
    logger.info(
        "Linked vocabularies: %s entries with %s namespaces from %s",
        len(linked_vocab_index),
        len(linked_vocab_index.namespaces),
        ", ".join(registries),
    )
    logger.info("Metric versions: %s", ", ".join(metric_versions))
    logger.info(
        "Debug mode (local reference lists): %s, max. content size: %s bytes, data files per assessment: %s",
        service.get("debug_mode"),
        preproc.max_content_size,
        preproc.data_files_limit,
    )


def main(config):
    logging.getLogger("connexion.operation").setLevel(logging.INFO)

    # --- Paths and preprocessing ---
    ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
    YAML_DIR = config["SERVICE"]["yaml_directory"]
    METRIC_YML_PATH = os.path.join(ROOT_DIR, YAML_DIR)

    preproc = Preprocessor()
    preproc.set_data_files_limit(int(config["SERVICE"]["data_files_limit"]))
    preproc.set_metric_yaml_path(METRIC_YML_PATH)

    is_debug = config.getboolean("SERVICE", "debug_mode")
    preproc.retrieve_licenses(is_debug)
    preproc.retrieve_datacite_re3repos()
    preproc.retrieve_metadata_standards()
    preproc.set_remote_log_info(config["SERVICE"].get("remote_log_host"), config["SERVICE"].get("remote_log_path"))
    preproc.set_max_content_size(config["SERVICE"]["max_content_size"])
    preproc.set_metadata_standards_secondary_evidence(
        config["SERVICE"].get("metadata_standards_secondary_evidence", "false")
    )
    preproc.set_google_custom_search_info(
        config["SERVICE"].get("google_custom_search_id"),
        config["SERVICE"].get("google_custom_search_api_key"),
        config["SERVICE"].get("google_web_search_enabled"),
    )

    # vocabulary index and lookup structures are built now, not during the first assessment
    linked_vocab_index = preproc.get_linked_vocab_index()
    log_startup_summary(preproc, config, linked_vocab_index)

    async_app = create_app(config)  # Connexion AsyncApp (ASGI)
    uvicorn.run(
        async_app, host=config["SERVICE"]["service_host"], port=int(config["SERVICE"]["service_port"]), log_level="info"
    )


if __name__ == "__main__":
    # --- Parse config ---
    my_path = os.path.abspath(os.path.dirname(__file__))
    parser = argparse.ArgumentParser()
    parser.add_argument("-c", "--config", required=True, help="Path to server.ini config file")
    args = parser.parse_args()

    config = configparser.ConfigParser()
    config.read(args.config)

    # --- Ensure log directory exists ---
    log_dir = os.path.join(my_path, config["SERVICE"]["logdir"])
    os.makedirs(log_dir, exist_ok=True)

    main(config)
