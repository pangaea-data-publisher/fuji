# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Records for metadata documents served with a wrong or too generic Content-Type.

F-UJI distinguishes three content types per document (``fuji_server/helper/mime_helper.py``):

* claimed:  the type attribute of the typed link (``<link rel="describedby" type="...">``)
* declared: the Content-Type header of the response
* detected: the type s-uji identifies from the content (``identify_content_types``)

The collectors parse a document as the detected type if the declared one is generic (application/xml,
application/json, text/plain, application/octet-stream ...) or contradicts the content
(``MetaDataCollector.parsing_content_type``). A typed link announcing XML which leads to RDF/XML is
parsed by the RDF collector, with the response the XML collector retrieved (no second request,
see ``test_no_repeated_requests``). A JSON linkset is recognised by its content as well.

The records reuse the shared documents, so the expected fields are those of the plain records
(``html-describedby-*``, ``sp-linkset``).
"""

from __future__ import annotations

import copy

from .expectations import (
    DATA_URL,
    DOC_DATACITE,
    DOC_DCAT,
    LANDING,
    SP_RDF,
    SP_XML,
    STD_DATACITE,
    STD_DCAT,
    TL_LINKS,
    merge,
)
from .expectations import RECORDS as _FORMAT_RECORDS

# cite-as and item links in the HTML head of the ct-* pages (values of the TYPED_LINKS source)
LINKS_IN_HEAD = {"object_identifier": LANDING, "object_content_identifier": {DATA_URL}}

CONTENT_TYPE_RECORDS: dict[str, dict] = {
    # <link rel=describedby type=application/xml> to RDF/XML, served as application/xml:
    # handed over from the XML to the RDF collector, merged as RDF (not as XML, not dropped)
    "ct-describedby-rdfxml-as-xml": {
        "sources": {"RDF_SIGNPOSTING_LINKS", "TYPED_LINKS"},
        "offered": {SP_RDF, TL_LINKS},
        "fields": merge(DOC_DCAT, LINKS_IN_HEAD),
    },
    # DataCite XML served as text/plain: parsed as XML because of its content
    "ct-describedby-xml-as-text": {
        "sources": {"XML_SIGNPOSTING_LINKS", "TYPED_LINKS"},
        "offered": {SP_XML, TL_LINKS},
        "fields": merge(DOC_DATACITE, LINKS_IN_HEAD),
    },
    # the link announces JSON-LD, the server (correctly) sends Turtle: the response decides
    "ct-describedby-jsonld-is-turtle": {
        "sources": {"RDF_SIGNPOSTING_LINKS", "TYPED_LINKS"},
        "offered": {SP_RDF, TL_LINKS},
        "fields": merge(DOC_DCAT, LINKS_IN_HEAD),
    },
    # an HTML error page served as application/rdf+xml is no RDF: nothing is harvested from it
    "ct-describedby-html-as-rdfxml": {"sources": set(), "offered": set(), "fields": {}},
    # JSON linkset served as text/plain or application/octet-stream: the same as sp-linkset
    "sp-linkset-text-plain": copy.deepcopy(_FORMAT_RECORDS["sp-linkset"]),
    "sp-linkset-octet-stream": copy.deepcopy(_FORMAT_RECORDS["sp-linkset"]),
}

CONTENT_TYPE_STANDARDS: dict[str, set] = {
    "ct-describedby-rdfxml-as-xml": {STD_DCAT},
    "ct-describedby-jsonld-is-turtle": {STD_DCAT},
    "ct-describedby-xml-as-text": {STD_DATACITE},
    "sp-linkset-text-plain": {STD_DATACITE, STD_DCAT},
    "sp-linkset-octet-stream": {STD_DATACITE, STD_DCAT},
}
