# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT
import logging
import time
from pathlib import Path

import requests

import yaml
from fuji_server.helper.linked_vocab_helper import LinkedVocabHelper


class Preprocessor:
    # static elements belong to the class.
    _instance = None

    all_metrics_list = []
    formatted_specification = {}
    total_metrics = 0
    total_licenses = 0
    METRIC_YML_PATH = None
    SPDX_URL = "https://raw.github.com/spdx/license-list-data/master/json/licenses.json"
    DATACITE_API_REPO = "https://api.datacite.org/repositories"
    RE3DATA_API = "https://re3data.org/api/beta/repositories"

    schema_org_context = []
    schema_org_creativeworks = []
    all_licenses = []
    licenses_source = None  # where the licence list came from (startup summary)
    re3repositories_source = None  # where the re3data repository list came from (startup summary)
    license_names = []
    metadata_standards = {}  # key=subject,value =[standards name]
    all_file_formats = {}
    science_file_formats = {}
    long_term_file_formats = {}
    open_file_formats = {}
    access_rights = {}
    re3repositories: dict[str, str] = {}
    linked_vocabs = []  # namespaces of the vocabularies in the ontology registries
    linked_vocab_index = None  # LinkedVocabIndex
    default_namespaces = []
    standard_protocols = {}
    resource_types = []
    identifiers_org_data = {}
    fuji_server_dir = Path(__file__).parent.parent  # project_root
    data_dir = fuji_server_dir / "data"
    header = {"Accept": "application/json"}
    logger = logging.getLogger(__name__)
    logger.setLevel(logging.DEBUG)  # allow debug+ messages

    if not logger.hasHandlers():
        ch = logging.StreamHandler()
        ch.setLevel(logging.DEBUG)
        formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
        ch.setFormatter(formatter)
        logger.addHandler(ch)

    data_files_limit = 3
    metric_specification = None
    remote_log_host = None
    remote_log_path = None
    max_content_size = 5000000
    # FsF-R1.3-01M: also count metadata standards whose namespaces are only used within a document
    # (e.g. Dublin Core terms in DCAT, GML in ISO 19139), see server.ini metadata_standards_secondary_evidence
    metadata_standards_secondary_evidence = False
    google_custom_search_id = None
    google_custom_search_api_key = None
    google_web_search_enabled = False
    browser = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    @classmethod
    def set_max_content_size(cls, size):
        cls.max_content_size = int(size)

    @staticmethod
    def as_bool(value, default=False):
        """Boolean of a config value (true/false, yes/no, on/off, 1/0); default if empty or unknown."""
        text = str(value).strip().lower() if value is not None else ""
        if text in ("true", "yes", "on", "1"):
            return True
        if text in ("false", "no", "off", "0"):
            return False
        return default

    @classmethod
    def set_metadata_standards_secondary_evidence(cls, value):
        cls.metadata_standards_secondary_evidence = cls.as_bool(value)

    @classmethod
    def set_remote_log_info(cls, host, path):
        if host:
            try:
                request = requests.get("http://" + host + path, timeout=10)
                if request.status_code == 200:
                    cls.remote_log_host = host
                    cls.remote_log_path = path
                else:
                    cls.logger.warning("Remote Logging not possible, URL response: " + str(request.status_code))
            except requests.exceptions.RequestException:
                cls.logger.warning("Remote Logging not possible, please correct : " + str(host) + " " + str(path))

    @classmethod
    def set_google_custom_search_info(cls, search_id, api_key, web_search):
        if api_key:
            cls.google_custom_search_id = search_id
            cls.google_custom_search_api_key = api_key
            cls.google_web_search_enabled = cls.as_bool(web_search)

    @classmethod
    def get_identifiers_org_data(cls):
        if not cls.identifiers_org_data:
            cls.retrieve_identifiers_org_data()
        return cls.identifiers_org_data

    @classmethod
    def retrieve_identifiers_org_data(cls):
        std_uri_path = cls.data_dir / "identifiers_org_resolver_data.yaml"
        with open(std_uri_path, encoding="utf-8") as f:
            identifiers_data = yaml.safe_load(f)
        if identifiers_data:
            for namespace in identifiers_data["payload"]["namespaces"]:
                cls.identifiers_org_data[namespace["prefix"]] = {
                    "pattern": namespace["pattern"],
                    "url_pattern": namespace["resources"][0]["urlPattern"],
                }

    @classmethod
    def get_resource_types(cls):
        if not cls.resource_types:
            cls.retrieve_resource_types()
        return cls.resource_types

    @classmethod
    def retrieve_resource_types(cls):
        ns = []
        ns_file_path = cls.data_dir / "ResourceTypes.txt"
        with open(ns_file_path, encoding="utf-8") as f:
            ns = [line.lower().rstrip() for line in f]
        if ns:
            cls.resource_types = ns

    @classmethod
    def retrieve_schema_org_context(cls):
        data = {}
        std_uri_path = cls.data_dir / "jsonldcontext.yaml"
        with open(std_uri_path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if data:
            for context, schemadict in data.get("@context").items():
                if isinstance(schemadict, dict):
                    schemauri = schemadict.get("@id")
                    if str(schemauri).startswith("schema:"):
                        cls.schema_org_context.append(str(context).lower())
            bioschema_context = cls.get_schema_org_creativeworks()
            cls.schema_org_context.extend(bioschema_context)
            cls.schema_org_context = list(set(cls.schema_org_context))

    @classmethod
    def retrieve_schema_org_creativeworks(cls, include_bioschemas=True):
        data = []
        cw_path = cls.data_dir / "creativeworktypes.txt"
        with open(cw_path, encoding="utf-8") as f:
            data = f.read().splitlines()
        if include_bioschemas:
            bs_path = cls.data_dir / "bioschemastypes.txt"
            with open(bs_path, encoding="utf-8") as f:
                bdata = f.read().splitlines()
                data.extend(bdata)
        cls.schema_org_creativeworks = [item.lower() for item in data]

    @classmethod
    def get_schema_org_creativeworks(cls, include_bioschemas=True):
        if not cls.schema_org_creativeworks:
            cls.retrieve_schema_org_creativeworks(include_bioschemas)
        return cls.schema_org_creativeworks

    @classmethod
    def get_schema_org_context(cls):
        if not cls.schema_org_context:
            cls.retrieve_schema_org_context()
        return cls.schema_org_context

    @classmethod
    def set_data_files_limit(cls, limit):
        cls.data_files_limit = limit

    @classmethod
    def set_metric_yaml_path(cls, yaml_metric_path):
        cls.METRIC_YML_PATH = yaml_metric_path

    @classmethod
    def retrieve_metrics_yaml(cls, yaml_metric_path):
        cls.METRIC_YML_PATH = yaml_metric_path
        try:
            with open(cls.METRIC_YML_PATH, encoding="utf-8") as stream:
                specification = yaml.load(stream, Loader=yaml.FullLoader)
        except yaml.YAMLError as e:
            cls.logger.error(e)
            return
        cls.all_metrics_list = specification["metrics"]
        cls.total_metrics = len(cls.all_metrics_list)
        # output format of http://localhost:1071/uji/api/v1/metrics
        cls.formatted_specification["total"] = cls.total_metrics
        cls.formatted_specification["metrics"] = cls.all_metrics_list

    @classmethod
    def retrieve_datacite_re3repos(cls):
        # retrieve all client id and re3data doi from datacite; the local copy is updated once a day
        re3dict_path = cls.data_dir / "repodois.yaml"
        try:
            use_local_copy = time.time() - re3dict_path.stat().st_mtime < 86400
        except OSError:
            use_local_copy = False
        if use_local_copy:
            with open(re3dict_path, encoding="utf-8") as f:
                cls.re3repositories = yaml.safe_load(f)
            cls.re3repositories_source = f"local copy {re3dict_path.name}, updated once a day"
        else:
            cls.logger.info("updating re3data dois")
            p = {"query": "re3data_id:*"}
            try:
                req = requests.get(cls.DATACITE_API_REPO, params=p, headers=cls.header, timeout=5)
                raw = req.json()
                for r in raw["data"]:
                    cls.re3repositories[r["id"]] = r["attributes"]["re3data"]
                while "next" in raw["links"]:
                    response = requests.get(raw["links"]["next"], headers=cls.header, timeout=5).json()
                    for r in response["data"]:
                        cls.re3repositories[r["id"]] = r["attributes"]["re3data"]
                    raw["links"] = response["links"]
                # fix wrong entry
                cls.re3repositories["bl.imperial"] = "http://doi.org/10.17616/R3K64N"
                with open(re3dict_path, "w", encoding="utf-8") as f2:
                    yaml.safe_dump(cls.re3repositories, f2)
                cls.re3repositories_source = "DataCite API"
            except (requests.exceptions.RequestException, ValueError, KeyError) as e:
                # keep the local copy, retry tomorrow
                cls.logger.error("Preprocessor Error: retrieving re3data dois failed -: %s", e)
                if re3dict_path.exists():
                    re3dict_path.touch()
                    with open(re3dict_path, encoding="utf-8") as f:
                        cls.re3repositories = yaml.safe_load(f)
                    cls.re3repositories_source = f"local copy {re3dict_path.name} (DataCite API not reachable)"

    @classmethod
    def get_access_rights(cls):
        if not cls.access_rights:
            path = cls.data_dir / "access_rights.yaml"
            with path.open(encoding="utf-8") as f:
                cls.access_rights = yaml.safe_load(f) or {}
        return cls.access_rights

    @classmethod
    def retrieve_licenses(cls, isDebugMode):
        data = None
        path = cls.data_dir / "licenses.yaml"
        # The repository can be found at https://github.com/spdx/license-list-data
        # https://spdx.org/spdx-license-list/license-list-overview
        if isDebugMode:  # use local file instead of downloading the file online
            with open(path, encoding="utf-8") as f:
                data = yaml.safe_load(f)
            cls.licenses_source = f"local copy {path.name}"
        else:
            try:
                r = requests.get(cls.SPDX_URL, timeout=10)
                try:
                    if r.status_code == 200:
                        resp = r.json()
                        data = resp["licenses"]
                        for d in data:
                            d["name"] = d["name"].lower()  # convert license name to lowercase
                        with open(path, "w", encoding="utf-8") as f:
                            yaml.safe_dump(data, f)
                        cls.licenses_source = "spdx.org"
                except (yaml.YAMLError, ValueError, KeyError) as exc1:
                    cls.logger.error(exc1)
            except requests.exceptions.RequestException as exc2:
                cls.logger.error(exc2)
            if not data and path.exists():
                # download failed: the local copy instead of no licences at all
                with open(path, encoding="utf-8") as f:
                    data = yaml.safe_load(f)
                cls.licenses_source = f"local copy {path.name} (spdx.org not reachable)"
        if data:
            cls.all_licenses = data
            for licenceitem in cls.all_licenses:
                seeAlso = licenceitem.get("seeAlso")
                # some cleanup to add modified licence URLs
                for licenceurl in seeAlso:
                    if "http:" in licenceurl:
                        altURL = licenceurl.replace("http:", "https:")
                    else:
                        altURL = licenceurl.replace("https:", "http:")
                    if altURL not in seeAlso:
                        seeAlso.append(altURL)
                    if licenceurl.endswith("/legalcode"):
                        altURL = licenceurl.replace("/legalcode", "")
                        if altURL not in seeAlso:
                            seeAlso.append(altURL)
            cls.total_licenses = len(data)
            cls.license_names = [d["name"] for d in data if "name" in d]

    @classmethod
    def retrieve_metadata_standards(cls):
        data = {}
        std_path = cls.data_dir / "metadata_standards.yaml"
        # generated from the metadata-schemes source files (originally the RDA Metadata Standards Catalog,
        # https://github.com/rd-alliance/metadata-catalog-dev)
        with open(std_path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if data:
            cls.metadata_standards = data

    @classmethod
    def retrieve_all_file_formats(cls):
        data = {}
        sci_file_path = cls.data_dir / "file_formats.yaml"
        with open(sci_file_path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if data:
            cls.all_file_formats = data

    @classmethod
    def retrieve_science_file_formats(cls, isDebugMode):
        data = {}
        if not cls.all_file_formats:
            cls.retrieve_all_file_formats()
        for file in cls.all_file_formats.values():
            if "scientific format" in file.get("reason"):
                domain = None
                if file.get("domain"):
                    domain = file.get("domain")[0]
                for mime in file.get("mime"):
                    data[mime] = domain
        if data:
            cls.science_file_formats = data

    @classmethod
    def retrieve_long_term_file_formats(cls, isDebugMode):
        data = {}
        if not cls.all_file_formats:
            cls.retrieve_all_file_formats()
        for file in cls.all_file_formats.values():
            if "long term format" in file.get("reason"):
                domain = None
                if file.get("domain"):
                    domain = file.get("domain")[0]
                for mime in file.get("mime"):
                    data[mime] = domain
        if data:
            cls.long_term_file_formats = data

    @classmethod
    def retrieve_open_file_formats(cls, isDebugMode):
        data = {}
        if not cls.all_file_formats:
            cls.retrieve_all_file_formats()
        for file in cls.all_file_formats.values():
            if "open format" in file.get("reason"):
                domain = None
                if file.get("domain"):
                    domain = file.get("domain")[0]
                for mime in file.get("mime"):
                    data[mime] = domain
        if data:
            cls.open_file_formats = data

    @classmethod
    def retrieve_standard_protocols(cls, isDebugMode):
        data = {}
        protocols_path = cls.data_dir / "standard_uri_protocols.yaml"
        with open(protocols_path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if data:
            cls.standard_protocols = data

    @classmethod
    def retrieve_default_namespaces(cls):
        ns = []
        ns_file_path = cls.data_dir / "default_namespaces.txt"
        with open(ns_file_path, encoding="utf-8") as f:
            ns = [line.rstrip().rstrip("/#") for line in f]
        if ns:
            cls.default_namespaces = ns

    @classmethod
    def get_linked_vocab_index(cls):
        if cls.linked_vocab_index is None:
            cls.retrieve_linked_vocab_index()
        return cls.linked_vocab_index

    @classmethod
    def retrieve_linked_vocab_index(cls):
        cls.linked_vocab_index = LinkedVocabHelper.default_index()
        cls.linked_vocabs = cls.linked_vocab_index.namespaces

    @classmethod
    def get_licenses(cls):
        if not cls.all_licenses:
            cls.retrieve_licenses(True)
        return cls.all_licenses, cls.license_names

    @classmethod
    def getRE3repositories(cls):
        if not cls.re3repositories:
            cls.retrieve_datacite_re3repos()
        return cls.re3repositories

    @classmethod
    def getLinkedVocabs(cls):
        """Namespaces of the vocabularies in the ontology registries."""
        return cls.get_linked_vocab_index().namespaces

    @classmethod
    def getDefaultNamespaces(cls):
        if not cls.default_namespaces:
            cls.retrieve_default_namespaces()
        return cls.default_namespaces

    @classmethod
    def get_total_licenses(cls):
        return cls.total_licenses

    @classmethod
    def get_custom_metrics(cls, wanted_fields):
        new_dict = {}
        if not cls.all_metrics_list:
            cls.retrieve_metrics_yaml(cls.METRIC_YML_PATH)
        for dictm in cls.all_metrics_list:
            new_dict[dictm["metric_identifier"]] = {k: v for k, v in dictm.items() if k in wanted_fields}
        return new_dict

    @classmethod
    def get_metadata_standards(cls) -> object:
        if not cls.metadata_standards:
            cls.retrieve_metadata_standards()
        return cls.metadata_standards

    @classmethod
    def get_science_file_formats(cls) -> object:
        if not cls.science_file_formats:
            cls.retrieve_science_file_formats(True)
        return cls.science_file_formats

    @classmethod
    def get_long_term_file_formats(cls) -> object:
        if not cls.long_term_file_formats:
            cls.retrieve_long_term_file_formats(True)
        return cls.long_term_file_formats

    @classmethod
    def get_open_file_formats(cls) -> object:
        if not cls.open_file_formats:
            cls.retrieve_open_file_formats(True)
        return cls.open_file_formats

    @classmethod
    def get_standard_protocols(cls) -> object:
        if not cls.standard_protocols:
            cls.retrieve_standard_protocols(True)
        return cls.standard_protocols
