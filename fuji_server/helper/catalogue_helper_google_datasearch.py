# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import logging
import os
import sqlite3 as sl

import pandas as pd
import requests

from fuji_server.helper.catalogue_helper import MetaDataCatalogue
from fuji_server.helper.preprocessor import Preprocessor


class MetaDataCatalogueGoogleDataSearch(MetaDataCatalogue):
    """A class to access Google Data Search metadata catalogue
    Attributes
    ----------
    isListed : bool, optional
        Boolean to check whether the metadata is listed in the metadata catalog,
        default is False

    Methods
    -------
    query(pid)
        Method to check whether the metadata given by PID is listed in Google Data Search
    create_list(google_cache_file)
    create_cache_db(google_cache_file)
    random_sample(limit)

    """

    def __init__(self, logger: logging.Logger | None = None, object_type=None):
        self.islisted = False

        self.logger = logger
        self.source = self.getEnumSourceNames().GOOGLE_DATASET.value
        self.google_cache_db_path = os.path.join(Preprocessor.fuji_server_dir, "data", "google_cache.db")

        self.google_custom_search_id = Preprocessor.google_custom_search_id
        self.google_custom_search_api_key = Preprocessor.google_custom_search_api_key
        self.object_type = object_type

    def query(self, pidlist):
        pidlist = [p for p in pidlist if p is not None]
        response = None
        found_google_links = None
        if not os.path.exists(self.google_cache_db_path):
            self.logger.warning(
                "FsF-F4-01M : Google Search Cache DB does not exist, see F-UJI installation instructions"
            )
        else:
            try:
                con = sl.connect(self.google_cache_db_path)
                with con:
                    # parameters: the PIDs come from harvested metadata (formerly put into the SQL text)
                    placeholders = ", ".join("?" for _ in pidlist)
                    dbres = con.execute(
                        f"SELECT LOWER(uri) FROM google_links where uri IN({placeholders})",
                        [str(pid).lower() for pid in pidlist],
                    )
                    found_google_links = dbres.fetchall()
            except Exception as e:
                self.logger.warning("FsF-F4-01M : Google Search Cache DB Query Error: -: E:" + str(e))

        if found_google_links:
            self.islisted = True
        elif self.google_custom_search_id and self.google_custom_search_api_key:
            for url_to_test in pidlist:
                found_at_google = self.query_google_custom_search(url_to_test, pidlist)
                if found_at_google:
                    self.islisted = True
                    break
        # do this on your own risk..

        if self.islisted:
            self.logger.info(
                "FsF-F4-01M : Found identifier in Google Dataset Search cache -:" + str(found_google_links)
            )
        else:
            self.logger.info("FsF-F4-01M : Identifier not listed in Google Dataset Search cache -:" + str(pidlist))

        return response

    def create_cache_db(self, google_cache_file):
        gs = pd.read_csv(google_cache_file)
        con = sl.connect(self.google_cache_db_path)
        gf = pd.DataFrame(pd.concat([gs["url"], gs["doi"]]), columns=["uri"]).drop_duplicates()
        gf["source"] = 0
        gf.to_sql("google_links", con, if_exists="replace", index=False)
        with con:
            con.execute("CREATE INDEX google_uri_index ON google_links (uri) ")
        con.close()

    def add_google_search_record(self, url_to_save, source=1):
        # three sourced (int) : 0 = from kaggle file, 1 = from custom search match, 2 = google search (scraped)
        con = sl.connect(self.google_cache_db_path)
        try:
            with con:
                # parameters: the URL comes from harvested metadata (formerly concatenated into the SQL text)
                con.execute("INSERT INTO google_links (uri, source) values (?, ?)", (str(url_to_save), source))
            return True
        except sl.Error as e:
            (self.logger or logging.getLogger(__name__)).warning(
                "FsF-F4-01M : Could not add URL to the Google search cache -: %s (%s)", url_to_save, e
            )
            return False
        finally:
            con.close()

    def query_google_custom_search(self, url_to_test, pidlist):
        url_to_test = str(url_to_test).strip()
        if str(self.object_type).strip().lower() == "dataset":
            found_url_in_google = False
            if self.google_custom_search_id and self.google_custom_search_api_key:
                try:
                    google_url = (
                        "https://customsearch.googleapis.com/customsearch/v1?cx="
                        + self.google_custom_search_id
                        + "&q=url:"
                        + url_to_test
                        + "&key="
                        + self.google_custom_search_api_key
                    )
                    res = requests.get(google_url)
                    if res:
                        try:
                            google_json = res.json()
                            if google_json.get("items"):
                                for google_item in google_json.get("items"):
                                    if google_item.get("link") == url_to_test:
                                        for url_to_save in pidlist:
                                            self.add_google_search_record(url_to_save)
                                        found_url_in_google = True
                        except ValueError as e:
                            self.logger.warning(f"FsF-F4-01M : Google Custom Search returned no valid JSON -: {e}")
                except Exception as e:
                    self.logger.warning("FsF-F4-01M : Google Custom Search Query Error: -: E:" + str(e))
            return found_url_in_google
