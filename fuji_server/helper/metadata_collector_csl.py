# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""CSL-JSON (Citation Style Language, citeproc JSON) via content negotiation.

doi.org answers ``Accept: application/vnd.citationstyles.csl+json`` for the DOIs of all major registration
agencies (DataCite, Crossref, mEDRA, JaLC, KISTI). The content differs a little between them:

* DataCite: ``categories`` (subjects), ``copyright`` (rights statement), ``version``
* Crossref: ``subject``, ``license`` (list with URL), ``link`` (full text / data links with content type),
  ``abstract`` as JATS XML, ``resource.primary.URL`` (landing page)

https://citeproc-js.readthedocs.io/en/latest/csl-json/markup.html

The fields are read with Mapper.CSL_JSON_MAPPING; this collector only converts the values.
"""

import json
import re

import jmespath

from fuji_server.helper.metadata_collector import MetaDataCollector, MetadataFormats, MetadataSources
from fuji_server.helper.metadata_mapper import Mapper
from fuji_server.helper.request_helper import AcceptTypes


class MetaDataCollectorCSL(MetaDataCollector):
    """Collects the metadata of a CSL-JSON item (citeproc JSON), requested by content negotiation."""

    # CSL item types -> resource types as used by the other collectors (DataCite resourceTypeGeneral)
    CSL_TYPES = {
        "dataset": "Dataset",
        "software": "Software",
        "article-journal": "JournalArticle",
        "article": "Preprint",
        "paper-conference": "ConferencePaper",
        "book": "Book",
        "chapter": "BookChapter",
        "report": "Report",
        "thesis": "Dissertation",
        "standard": "Standard",
        "map": "Image",
        "graphic": "Image",
        "motion_picture": "Audiovisual",
        "webpage": "Text",
    }
    # keys that only CSL-JSON items have: at least one of them besides "type"
    CSL_KEYS = ("issued", "author", "DOI", "container-title", "citation-key", "title")

    def __init__(self, mapping=Mapper.CSL_JSON_MAPPING, pid_url=None, loggerinst=None):
        super().__init__(logger=loggerinst, mapping=mapping)
        self.pid_url = pid_url
        self.accept_type = AcceptTypes.csl_json

    @classmethod
    def is_csl_item(cls, item):
        return isinstance(item, dict) and isinstance(item.get("type"), str) and any(k in item for k in cls.CSL_KEYS)

    @staticmethod
    def _first(value):
        if isinstance(value, list):
            return next((v for v in value if v not in (None, "")), None)
        return value

    @staticmethod
    def _as_list(value):
        if value in (None, ""):
            return []
        return value if isinstance(value, list) else [value]

    @staticmethod
    def name_of(person):
        """CSL name object -> 'Family, Given' (or the literal name)."""
        if not isinstance(person, dict):
            return str(person) if person else None
        if person.get("literal"):
            return str(person["literal"]).strip()
        parts = [str(person.get(k)).strip() for k in ("family", "given") if person.get(k)]
        return ", ".join(parts) if parts else (person.get("name") or None)

    @staticmethod
    def date_of(date):
        """CSL date ({"date-parts": [[2024, 1, 3]]}, raw or literal) -> ISO 8601 date (YYYY, YYYY-MM or YYYY-MM-DD)."""
        if not isinstance(date, dict):
            return str(date) if date else None
        parts = date.get("date-parts")
        if isinstance(parts, list) and parts and isinstance(parts[0], list) and parts[0]:
            try:
                numbers = [int(p) for p in parts[0][:3]]
            except (TypeError, ValueError):
                numbers = []
            if numbers:
                return "-".join([f"{numbers[0]:04d}"] + [f"{n:02d}" for n in numbers[1:]])
        return date.get("raw") or date.get("literal") or None

    @staticmethod
    def strip_markup(text):
        """Abstracts from Crossref are JATS XML (<jats:p>...</jats:p>)."""
        if not text:
            return None
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(text))).strip() or None

    def map_item(self, item):
        """CSL-JSON item -> F-UJI metadata dict: Mapper.CSL_JSON_MAPPING, then the conversions JMESPath cannot do."""
        metadata = jmespath.search(self.metadata_mapping.value, item) or {}
        identifiers = []
        for identifier in metadata.get("object_identifier") or []:
            identifier = str(identifier).strip()
            if identifier.startswith("10."):  # the DOI field holds the bare DOI
                identifier = "https://doi.org/" + identifier
            if identifier.startswith("http") and identifier not in identifiers:
                identifiers.append(identifier)
        metadata["object_identifier"] = identifiers
        metadata["title"] = self._first(metadata.get("title"))
        for role in ("creator", "contributor"):
            metadata[role] = [n for n in (self.name_of(p) for p in self._as_list(metadata.get(role))) if n]
        parts = metadata.get("publication_date")
        metadata["publication_date"] = self.date_of({"date-parts": [parts]}) if isinstance(parts, list) else None
        metadata["summary"] = self.strip_markup(metadata.get("summary"))
        keywords = []
        for value in metadata.get("keywords") or []:
            if isinstance(value, list):  # categories (DataCite), subject (Crossref)
                keywords.extend(str(k).strip() for k in value if str(k).strip())
            else:  # CSL "keyword": one comma separated string
                keywords.extend(k.strip() for k in str(value).split(",") if k.strip())
        metadata["keywords"] = list(dict.fromkeys(keywords))
        csl_type = str(metadata.get("object_type") or "")
        metadata["object_type"] = self.CSL_TYPES.get(csl_type, csl_type or None)
        metadata["license"] = [lic for lic in metadata.get("license") or [] if isinstance(lic, str) and lic]
        metadata["object_content_identifier"] = [
            dict(content, size=None)
            for content in metadata.get("object_content_identifier") or []
            if content.get("url")
        ]
        return {k: v for k, v in metadata.items() if v not in (None, [], "")}

    async def parse_metadata(self):
        """Request CSL-JSON from the PID (DOI) or landing page URL.

        Returns
        -------
        MetadataSources or None
            source of the metadata
        dict
            metadata
        """
        source_name = None
        csl_metadata = {}
        if self.pid_url:
            self.logger.info("FsF-F2-01M : Trying to retrieve CSL-JSON metadata")
            response = await self.request(self.pid_url)
            item = None
            if response and response.content:
                try:
                    item = json.loads(response.content)
                except ValueError as e:  # e.g. the landing page answered with HTML
                    self.logger.info(
                        f"FsF-F2-01M : Expected CSL-JSON but received -: {response.content_type}, {self.pid_url} ({e})"
                    )
            if isinstance(item, list):  # a list of items: the first one describes the object
                item = item[0] if item else None
            if self.is_csl_item(item):
                csl_metadata = self.map_item(item)
                if csl_metadata:
                    self.metadata_format = MetadataFormats.JSON
                    self.namespaces.append("https://citationstyles.org/")
                    source_name = MetadataSources.CSL_JSON_NEGOTIATED
                    self.logger.info(f"FsF-F2-01M : Found CSL-JSON metadata -: {list(csl_metadata)}")
            elif item is not None:
                self.logger.info("FsF-F2-01M : Received JSON is not a CSL-JSON item")
        return source_name, csl_metadata
