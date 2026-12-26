# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import logging
import sqlite3

from fuji_server.helper.catalogue_helper_google_datasearch import MetaDataCatalogueGoogleDataSearch


def test_google_cache_with_quote_in_url(tmp_path):
    """URLs and PIDs are passed as SQL parameters (formerly concatenated into the SQL text)."""
    db = tmp_path / "google_cache.db"
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE google_links (uri TEXT, source INTEGER)")
    helper = MetaDataCatalogueGoogleDataSearch(logger=logging.getLogger("test"), object_type="dataset")
    helper.google_cache_db_path = str(db)
    url = "https://example.org/data?name=o'brien"
    assert helper.add_google_search_record(url) is True
    helper.query([url, "https://example.org/other"])
    assert helper.islisted
