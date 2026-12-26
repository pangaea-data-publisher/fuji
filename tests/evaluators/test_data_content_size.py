# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Sizes in FsF-R1-01M (``FAIREvaluatorDataContentMetadata``).

* ``size_matches``: a size given in the metadata with a unit ("130.05 MB") is compared with the size in bytes
  found, converted into that unit (1000 or 1024) and rounded to the given precision
* ``testRessourceDataTypeAndSizeGiven`` (FsF-R1-01M-2): size and type of the whole resource count also if data
  files are accessible; the type is object_format or the types of the data links

The evaluator is created without a FAIRCheck (``__new__``).
"""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest

from fuji_server.evaluators.fair_evaluator_data_content_metadata import FAIREvaluatorDataContentMetadata

LOGGER = logging.getLogger(__name__)
TSV = "text/tab-separated-values"


@pytest.mark.parametrize(
    ("claimed", "found", "expected"),
    [
        ("2048", 2048, True),
        (2048, "2048", True),
        ("2048 bytes", 2048, True),
        ("2048 B", 2048, True),
        ("2048", 2049, False),
        # Zenodo: 130.05 MB (decimal units)
        ("130.05 MB", 130_050_000, True),
        ("130.05 MB", 130_054_999, True),
        ("130.05 MB", 130_060_000, False),
        # binary units
        ("1 KiB", 1024, True),
        ("1 KiB", 1000, True),  # 0.98 KiB, rounds to 1 KiB
        ("1 KiB", 1600, False),  # 1.56 KiB
        ("1.5 GiB", 1.5 * 1024**3, True),
        # kB / MB written for 1024 as well
        ("2 kB", 2048, True),
        ("2 kB", 2000, True),
        ("1,2 MB", 1_200_000, True),  # decimal comma
        ("3MB", 3 * 1024**2 + 100, True),  # no decimals: rounded to whole MB
        ("3MB", 4_000_000, False),
    ],
)
def test_size_matches(claimed, found, expected):
    assert FAIREvaluatorDataContentMetadata.size_matches(claimed, found) is expected


@pytest.mark.parametrize("claimed", ["about 2 MB", "2 parsecs", "", None])
def test_unreadable_sizes(claimed):
    with pytest.raises(ValueError):
        FAIREvaluatorDataContentMetadata.size_matches(claimed, 2048)


def _evaluator(metadata_merged, test_defined=True):
    evaluator = FAIREvaluatorDataContentMetadata.__new__(FAIREvaluatorDataContentMetadata)
    evaluator.logger = LOGGER
    evaluator.metric_identifier = "FsF-R1-01M"
    evaluator.isTestDefined = lambda test_id: test_defined
    evaluator.getTestConfigScore = lambda test_id: 1
    evaluator.setMetricTestResults = lambda *args, **kwargs: None
    evaluator.metric_tests = {"FsF-R1-01M-2": SimpleNamespace(metric_test_maturity_config=2)}
    evaluator.test_passed = []
    evaluator.score = SimpleNamespace(earned=0)
    evaluator.maturity = 0
    evaluator.data_content_descriptors = []
    evaluator.fuji = SimpleNamespace(metadata_merged=metadata_merged, LOG_SUCCESS=25)
    return evaluator


def _descriptors(evaluator):
    return {d.descriptor: d.descriptor_value for d in evaluator.data_content_descriptors}


def test_object_size_with_type_of_the_data_links():
    """Zenodo: size of the whole record, data links with type but without size."""
    evaluator = _evaluator(
        {
            "object_size": "130.05 MB",
            "object_content_identifier": [
                {"url": "https://zenodo.org/api/records/6671510/files/x.tsv/content", "type": TSV},
                {"url": "https://zenodo.org/records/6671510/files/x.tsv", "type": TSV},
            ],
        }
    )
    assert evaluator.testRessourceDataTypeAndSizeGiven()
    assert evaluator.test_passed == ["FsF-R1-01M-2"]
    assert evaluator.score.earned == 1
    assert _descriptors(evaluator) == {"file (object) size": "130.05 MB", "file (object) type": TSV}


def test_object_format_comes_first():
    evaluator = _evaluator(
        {
            "object_size": "2 GB",
            "object_format": "application/zip",
            "object_content_identifier": [{"url": "https://e.org/a.csv", "type": "text/csv"}],
        }
    )
    assert evaluator.testRessourceDataTypeAndSizeGiven()
    assert _descriptors(evaluator)["file (object) type"] == "application/zip"


def test_several_types_of_data_links():
    evaluator = _evaluator(
        {
            "object_size": "2 GB",
            "object_content_identifier": [
                {"url": "https://e.org/a.csv", "type": "text/csv"},
                {"url": "https://e.org/b.nc", "type": "application/x-netcdf"},
                {"url": "https://e.org/c"},
            ],
        }
    )
    assert evaluator.testRessourceDataTypeAndSizeGiven()
    assert _descriptors(evaluator)["file (object) type"] == ["text/csv", "application/x-netcdf"]


@pytest.mark.parametrize(
    "metadata_merged",
    [
        {"object_size": "130.05 MB"},  # no type at all
        {"object_size": "130.05 MB", "object_content_identifier": [{"url": "https://e.org/a"}]},
        {"object_format": "text/csv", "object_content_identifier": [{"url": "https://e.org/a", "type": TSV}]},
    ],
)
def test_size_and_type_are_needed(metadata_merged):
    evaluator = _evaluator(metadata_merged)
    assert not evaluator.testRessourceDataTypeAndSizeGiven()
    assert evaluator.score.earned == 0
    assert evaluator.data_content_descriptors == []


def test_not_scored_twice():
    """-2 passed already by the data files: no second score, no object level descriptors."""
    evaluator = _evaluator({"object_size": "130.05 MB", "object_format": TSV})
    evaluator.test_passed = ["FsF-R1-01M-2"]
    assert evaluator.testRessourceDataTypeAndSizeGiven()
    assert evaluator.score.earned == 0
    assert evaluator.data_content_descriptors == []


def test_test_not_defined_in_the_metric():
    evaluator = _evaluator({"object_size": "130.05 MB", "object_format": TSV}, test_defined=False)
    assert not evaluator.testRessourceDataTypeAndSizeGiven()
