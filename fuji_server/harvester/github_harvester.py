# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import os
import re
import time
from configparser import ConfigParser
from pathlib import Path

from github import Auth, Github
from github.GithubException import UnknownObjectException

import yaml


class GithubHarvester:
    def __init__(self, id, logger, host="https://github.com", verbose=True):
        # Read Github API access token from config file.
        config = ConfigParser()
        config.read(os.path.join(os.path.abspath(os.path.dirname(__file__)), "../config/github.ini"))
        self.logger = logger
        self.id = id
        self.host = host
        self.verbose = verbose
        self.authenticate(config)
        self.data = {}  # dictionary with all info
        fuji_server_dir = Path(__file__).parent.parent  # project_root
        software_file_path = fuji_server_dir / "data" / "software_file.yaml"
        with open(software_file_path) as f:
            self.files_map = yaml.safe_load(f)

    def authenticate(self, config):
        """Runs every time a new harvesting request comes in, as the harvester is re-initialised every time. Picks a token (if available) and initialises the pyGithub handle.

        Args:
            config (dict): parsed configuration dictionary
        """
        token_file = config["ACCESS"]["token_file"]
        token_to_use = None
        if token_file != "":
            with open(token_file) as f:
                token_list = f.read().splitlines()
            # find a token with enough remaining requests, or the one with most remaining if none available
            fallback_max_token = None
            fallback_max_rate_limit = 0
            for token in token_list:
                try:
                    rate_limit = Github(auth=Auth.Token(token)).get_rate_limit()
                    if rate_limit.core.remaining >= 1000 and rate_limit.search.remaining >= 2:
                        token_to_use = token
                        break
                    elif rate_limit.core.remaining > fallback_max_rate_limit:
                        fallback_max_rate_limit = rate_limit.core.remaining
                        fallback_max_token = token
                except:  # ignore expired or invalid tokens
                    pass
            if token_to_use is None:
                token_to_use = fallback_max_token
        else:
            token = config["ACCESS"]["token"]
            if token != "":
                token_to_use = token
        if token_to_use is not None:  # found a token, one way or another
            # token_to_use: formerly 'token', i.e. the last token of the list also when a fallback was chosen
            auth = Auth.Token(token_to_use)
            if self.verbose:
                rate_limit = Github(auth=auth).get_rate_limit()
                self.logger.info(
                    f"FRSM-09-A1 : GitHub API with token ending on '{token_to_use[-4:]}', remaining requests -: "
                    f"core {rate_limit.core.remaining}, search {rate_limit.search.remaining}"
                )
        else:  # empty token, so no authentication possible (rate limit will be much lower)
            auth = None
            self.logger.warning(
                "FRSM-09-A1 : Running in unauthenticated mode. Capabilities are limited."
            )  # TODO: would be better if it were a general warning!
        if self.host != "https://github.com":
            base_url = f"{self.host}/api/v3"
            self.handle = Github(auth=auth, base_url=base_url)
        else:
            self.handle = Github(auth=auth)

    def harvest(self):
        tic = time.perf_counter()
        # check if it's a URL or repo ID
        # NOTE: this should probably be handled by IdentifierHelper, but I don't understand that module yet.
        if self.id.count("/") > 1:  # URL
            _, self.username, self.repo_name = self.id.rsplit("/", 2)
        else:  # repo ID
            self.username, self.repo_name = self.id.split("/")
        self.repo_id = "/".join([self.username, self.repo_name])

        # access repo via GitHub API
        try:
            repo = self.handle.get_repo(self.repo_id)
        except UnknownObjectException:
            self.logger.warning(f"FRSM-09-A1 : Repository not found on GitHub (or not accessible) -: {self.repo_id}")
            return

        # harvesting
        try:  # LICENSE in metadata
            license_metadata = repo.get_license()
            self.data["license_path"] = license_metadata.path
            self.data["license"] = license_metadata.license.name
        except UnknownObjectException:
            pass

        # identify source code (sample files in the main language used in the repo)
        repo_languages = repo.get_languages()
        if repo_languages != {}:
            self.data["languages"] = repo_languages
        main_source_code_language = repo.language
        if main_source_code_language is not None:
            self.data["main_language"] = main_source_code_language
            query = f' repo:{self.repo_id} language:"{main_source_code_language}"'  # needs the space in front as every query needs a string to match on
            source_code_files = self.handle.search_code(query)
            # extract code of up to n=5 files
            n = min(5, source_code_files.totalCount)
            source_code_samples = []
            for i in range(n):
                source_code_samples.append(
                    {
                        "path": source_code_files[i].path,
                        "language": main_source_code_language,
                        "content": source_code_files[i].decoded_content,
                    }
                )
            if len(source_code_samples) > 0:
                self.data["source_code_samples"] = source_code_samples

        self.retrieve_all(repo)
        toc = time.perf_counter()
        if self.verbose:
            self.logger.debug(f"FRSM-09-A1 : GitHub harvesting took {toc - tic:.2f} s")

    def retrieve_all(self, repo):
        file_pattern = r"|".join([rf"(?P<{k}>{'|'.join(v['pattern'])})" for k, v in self.files_map.items()])
        repo_contents = repo.get_contents("")
        while repo_contents:
            content_file = repo_contents.pop(0)
            if content_file.type == "dir":
                repo_contents.extend(repo.get_contents(content_file.path))
            else:
                m = re.fullmatch(file_pattern, content_file.path)
                if m is not None and any(m.groupdict().values()):
                    for k, v in m.groupdict().items():
                        if v is not None:
                            if self.files_map[k]["parse"] == "full":
                                file_entry = {
                                    "name": content_file.name,
                                    "path": content_file.path,
                                    "content": content_file.decoded_content,
                                }
                            elif self.files_map[k]["parse"] == "file_name":
                                file_entry = {"name": content_file.name, "path": content_file.path}
                            else:
                                self.logger.warning(
                                    f"FRSM-09-A1 : Parsing strategy {self.files_map[k]['parse']} is currently not implemented. Choose one of 'full' or 'file_name' for files {k}. Defaulting to parsing strategy 'file_name'."
                                )
                                file_entry = {"name": content_file.name, "path": content_file.path}
                            try:
                                self.data[k].append(file_entry)
                            except KeyError:
                                self.data[k] = [file_entry]
