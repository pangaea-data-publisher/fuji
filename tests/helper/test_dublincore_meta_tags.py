# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Embedded Dublin Core / plain HTML meta tags"""

import logging

import pytest

from fuji_server.helper.metadata_collector_dublincore import MetaDataCollectorDublinCore
from fuji_server.helper.metadata_mapper import Mapper


@pytest.mark.parametrize(
    "tags, expected",
    [
        ([("Author", "NIH/NLM/NCBI/IEB/CDD group")], {"creator": "NIH/NLM/NCBI/IEB/CDD group"}),
        ([("author", "A"), ("AUTHOR", "B")], {"creator": ["A", "B"]}),
        ([("Creator", "A"), ("author", "B"), ("Title", "T")], {"creator": "A", "title": "T"}),
        ([("DC.creator", "A"), ("author", "B")], {"creator": "A"}),
        ([("citation_author", "A"), ("article:author", "B"), ("viewport", "x")], {}),
    ],
)
def test_html_author(tags, expected):
    """The HTML meta tag "author" (any case) is the creator, unless a creator or Dublin Core tags are given."""
    html = "<html><head>" + "".join(f'<meta name="{n}" content="{c}">' for n, c in tags) + "</head></html>"
    collector = MetaDataCollectorDublinCore(html, Mapper.DC_MAPPING, logging.getLogger("test_dc"))
    assert collector.parse_metadata()[1] == expected
