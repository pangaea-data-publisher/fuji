# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Records for typed relations whose target is a blank node (FsF-I3-01M).

For FsF-I3-01M it only matters that a typed relation exists and that something is linked with it, not
what the target is. A schema.org object without ``@id`` is a blank node in RDF; if it has a ``url``,
``identifier`` or ``sameAs`` that value is reported, otherwise the blank node itself (as in F-UJI 4.0.1).
Its id is generated anew in every run, so ``related_resources`` uses ``ANY_TARGET`` as key: some related
resource with this relation type (see ``test_parsing.check_special``).
"""

from __future__ import annotations

from .expectations import BASE, EMB_JSONLD, TITLE
from .expectations import RECORDS as _FORMAT_RECORDS

# key in an expected related_resources dict: any target with the given relation type
ANY_TARGET = "*"

EMBEDDED = {"sources": {"SCHEMAORG_EMBEDDED"}, "offered": {EMB_JSONLD}}

RELATION_RECORDS: dict[str, dict] = {
    # "includedInDataCatalog": {"@type": "DataCatalog", "name": "..."} - name only, as data.icos-cp.eu does
    "rel-catalog-name-only": {
        **EMBEDDED,
        "fields": {"title": TITLE, "related_resources": {ANY_TARGET: "includedInDataCatalog"}},
    },
    # "isPartOf": a Dataset without @id or url whose identifier is a PropertyValue (itself a blank node)
    "rel-ispartof-propertyvalue": {
        **EMBEDDED,
        "fields": {"title": TITLE, "related_resources": {ANY_TARGET: "isPartOf"}},
    },
}

# the catalogue of emb-jsonld-included-in-catalog is a blank node with url: the url is the reported target
_FORMAT_RECORDS["emb-jsonld-included-in-catalog"]["fields"]["related_resources"] = {BASE + "/": "includedInDataCatalog"}
