# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Resource type of the evaluated object (FsF-R1-01M-1a, ``FAIREvaluatorDataContentMetadata.subtestResourceTypeGiven``).

Vocabularies (owl:Ontology, skos:ConceptScheme, skos:Collection, schema:DefinedTermSet) are valid resource types
and are evaluated like datasets: no "does not identify itself as a dataset" error. Type URIs are reduced to their
local name after the last "/" or "#".

The evaluator is created without a FAIRCheck (``__new__``); the subtest needs only the merged metadata, the list
of valid resource types (fuji_server/data/ResourceTypes.txt) and the metric version.
"""

from __future__ import annotations

import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

import fuji_server
from fuji_server.evaluators.fair_evaluator_data_content_metadata import FAIREvaluatorDataContentMetadata

LOGGER = logging.getLogger(__name__)
RESOURCE_TYPES_FILE = Path(fuji_server.__file__).parent / "data" / "ResourceTypes.txt"


def _valid_resource_types():
    return [line.strip().lower() for line in RESOURCE_TYPES_FILE.read_text().splitlines() if line.strip()]


def _evaluator(object_type, metric_version=0.5):
    evaluator = FAIREvaluatorDataContentMetadata.__new__(FAIREvaluatorDataContentMetadata)
    evaluator.logger = LOGGER
    evaluator.metric_identifier = "FsF-R1-01M"
    evaluator.getTestConfigScore = lambda test_id: 1
    evaluator.setMetricTestResults = lambda *args, **kwargs: None
    evaluator.output = SimpleNamespace(object_type=None)
    evaluator.fuji = SimpleNamespace(
        metadata_merged={"object_type": object_type},
        VALID_RESOURCE_TYPES=_valid_resource_types(),
        metric_helper=SimpleNamespace(get_metric_version=lambda: metric_version),
        LOG_SUCCESS=25,
    )
    return evaluator


@pytest.mark.parametrize("name", ["ontology", "conceptscheme", "collection", "definedtermset", "dataset"])
def test_vocabulary_types_are_valid_resource_types(name):
    assert name in _valid_resource_types()


@pytest.mark.parametrize(
    "object_type",
    [
        "http://www.w3.org/2002/07/owl#Ontology",
        "http://www.w3.org/2004/02/skos/core#ConceptScheme",
        "http://www.w3.org/2004/02/skos/core#Collection",
        "DefinedTermSet",
    ],
)
def test_vocabularies_are_evaluated_like_datasets(object_type, caplog):
    evaluator = _evaluator(object_type)
    with caplog.at_level(logging.INFO, logger=__name__):
        assert evaluator.subtestResourceTypeGiven()
    assert "identifies itself as a vocabulary or ontology" in caplog.text
    assert "does not identify itself" not in caplog.text
    assert "Unknown resource type" not in caplog.text


@pytest.mark.parametrize(
    ("object_type", "local_name"),
    [
        ("http://www.w3.org/ns/dcat#Dataset", "dataset"),  # before: "dcat#dataset", not a valid type
        ("http://schema.org/Dataset", "dataset"),
        ("http://purl.org/dc/dcmitype/Dataset/", "dataset"),
    ],
)
def test_type_uris_are_reduced_to_the_local_name(object_type, local_name, caplog):
    evaluator = _evaluator(object_type)
    with caplog.at_level(logging.INFO, logger=__name__):
        assert evaluator.subtestResourceTypeGiven()
    assert f"['{local_name}']" in caplog.text
    assert "does not identify itself" not in caplog.text


def test_other_types_still_get_the_error(caplog):
    evaluator = _evaluator("http://schema.org/SoftwareSourceCode")
    with caplog.at_level(logging.INFO, logger=__name__):
        evaluator.subtestResourceTypeGiven()
    assert "does not identify itself as a “dataset” but as ['softwaresourcecode']" in caplog.text
