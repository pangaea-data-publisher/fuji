# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import pytest

from fuji_server.helper.metric_helper import MetricHelper


@pytest.mark.parametrize(
    "metric_file, name, number",
    [
        ("metrics_v0.5", "0.5", 0.5),
        ("metrics_v0.8", "0.8", 0.8),
        # suffixed versions: the name keeps the suffix, comparisons use the number
        ("metrics_v0.7_software", "0.7_software", 0.7),
        ("metrics_v0.7_software_cessda", "0.7_software_cessda", 0.7),
    ],
)
def test_metric_version(metric_file, name, number):
    helper = MetricHelper(metric_file)
    assert helper.metric_version == name
    assert helper.get_metric_version() == number
    assert helper.get_metric_version() >= 0.5
