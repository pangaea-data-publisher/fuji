# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import logging
import os
import re

import yaml
from fuji_server.helper.preprocessor import Preprocessor


class MetricHelper:
    def __init__(self, metric_input_file_name, logger=None):
        self.metric_specification = "https://doi.org/10.5281/zenodo.6461229"
        self.formatted_specification = {}
        self.metric_file_name = metric_input_file_name
        self.metric_version = None
        self.total_metrics = 0
        self.all_metrics_list = None
        # match FsF or FAIR4RS metric (test) identifiers
        self.metric_regex = r"^FsF-[FAIR][0-9]?(\.[0-9])?-[0-9]+[MD]+|FRSM-[0-9]+-[FAIR][0-9]?(\.[0-9])?"
        self.metric_test_regex = r"FsF-[FAIR][0-9]?(\.[0-9])?-[0-9]+[MD]+(-[0-9\+]+[a-z]?)|^FRSM-[0-9]+-[FAIR][0-9]?(\.[0-9])?(?:-[a-zA-Z]+)?(-[0-9]+)?"
        self.config = {}
        if logger:
            self.logger = logger
        else:
            self.logger = logging.getLogger()
        # the version is the full name of the metrics file (0.8, 0.5env, 0.6a2a, 0.7_software_cessda);
        # formerly only suffixes like _software were kept, so 0.6a2a was reported as 0.6 and
        # 0.7_software_cessda as 0.7_software
        ym = re.match(r"(?:metrics_v)?([0-9]+\.[0-9]+\w*?)(?:\.yaml)?$", str(metric_input_file_name))
        if ym:
            metric_file_name = ""
            self.metric_version = ym[1]

            if not str(metric_input_file_name).endswith(".yaml"):
                metric_input_file_name = str(metric_input_file_name) + ".yaml"
            if not str(metric_input_file_name).startswith("metrics_v"):
                metric_input_file_name = "metrics_v" + metric_input_file_name
            if metric_input_file_name:
                metric_file_name = metric_input_file_name

            metric_yml_path = Preprocessor.METRIC_YML_PATH

            self.logger.debug(
                "Loading metrics %s (version %s) from %s", metric_file_name, self.metric_version, metric_yml_path
            )
            specification = {}
            try:
                stream = open(os.path.join(metric_yml_path, metric_file_name), encoding="utf8")
                specification = yaml.load(stream, Loader=yaml.FullLoader)
            except FileNotFoundError as e:
                self.logger.error("Metrics file not found -: %s", e)
            except yaml.YAMLError as e:
                self.logger.error("Metrics file is no valid YAML -: %s", e)
            if specification:
                self.config = specification.get("config")
                if self.config.get("metric_specification"):
                    self.metric_specification = self.config.get("metric_specification")
                self.all_metrics_list = specification["metrics"]
                self.total_metrics = len(self.all_metrics_list)
                self.logger.debug("Loaded %s metrics", self.total_metrics)
                # expected output format of http://localhost:1071/uji/api/v1/metrics
                self.formatted_specification["total"] = self.total_metrics
                self.formatted_specification["metrics"] = self.all_metrics_list
        else:
            self.logger.error("Invalid metrics file name -: %s", metric_input_file_name)

    def get_metrics_config(self):
        if self.config:
            return self.config
        else:
            return {}

    def get_custom_metrics(self, wanted_fields):
        new_dict = {}
        if self.all_metrics_list:
            for dictm in self.all_metrics_list:
                tm = re.search(self.metric_regex, str(dictm.get("metric_identifier")))
                if tm:
                    agnostic_identifier = tm[0]
                    new_dict[agnostic_identifier] = {k: v for k, v in dictm.items() if k in wanted_fields}
                    new_dict[agnostic_identifier]["agnostic_identifier"] = agnostic_identifier
                    new_dict[agnostic_identifier]["metric_identifier"] = dictm.get("metric_identifier")

                    if isinstance(dictm.get("metric_tests"), list):
                        for dictt in dictm.get("metric_tests"):
                            ttm = re.search(self.metric_test_regex, str(dictt.get("metric_test_identifier")))
                            if ttm:
                                agnostic_test_identifier = ttm[0]
                                dictt["agnostic_test_identifier"] = agnostic_test_identifier
                            else:
                                self.logger.error(
                                    "Invalid YAML defined Metric Test: " + str(dictt.get("metric_test_identifier"))
                                )
                else:
                    self.logger.error("Invalid YAML defined Metric: " + str(dictm.get("metric_identifier")))
        else:
            self.logger.error("No YAML defined Metric seems to exist: metric yaml could be malformed")
        return new_dict

    def get_metric_version(self):
        """Numeric metric version for comparisons (>= 0.8 ...): '0.7_software' -> 0.7, 0 if unknown.
        metric_version keeps the full name (with suffix) for the results."""
        match = re.match(r"\d+(?:\.\d+)?", str(self.metric_version or ""))
        return float(match[0]) if match else 0

    def get_metric(self, metric_id):
        metric = {}
        for listed_metric in self.all_metrics_list:
            if listed_metric.get("metric_identifier") == metric_id:
                metric = listed_metric
            else:
                for metric_test in listed_metric.get("metric_tests"):
                    if metric_test.get("metric_test_identifier") == metric_id:
                        metric = listed_metric
        return metric

    def get_metrics(self):
        return self.formatted_specification
