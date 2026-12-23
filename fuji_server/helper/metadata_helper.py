# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT


from fuji_server.helper.namespace_matcher import NamespaceMatcher
from fuji_server.helper.preprocessor import Preprocessor

# identifier types of metadata_standards.yaml which are compared as prefix:
# URIs below a namespace or schema location belong to the same standard (versions, sub-namespaces)
PREFIX_IDENTIFIER_TYPES = ("namespace", "schema")


# catalogues of metadata standards: name in a metrics file (required: source) -> name for the log
STANDARD_CATALOGUES = {"rd-alliance.org": "RDA Metadata Standards Catalog", "fairsharing.org": "FAIRsharing"}


def standard_catalogues(identifiers):
    """Catalogues which list a standard, according to its identifiers in metadata_standards.yaml:
    {"rd-alliance.org": url, "fairsharing.org": url}. An own number of F-UJI (fuji:m...) is no listing."""
    listed = {}
    for identifier in identifiers or []:
        value = str(identifier.get("value") or "")
        if value.lower().startswith("msc:"):
            listed.setdefault("rd-alliance.org", "https://rdamsc.bath.ac.uk/msc/" + value.split(":")[-1])
        elif value.lower().startswith("https://rdamsc.bath.ac.uk/msc/"):
            listed.setdefault("rd-alliance.org", value)
        elif value.lower().startswith(("https://doi.org/10.25504/fairsharing.", "https://fairsharing.org/")):
            listed.setdefault("fairsharing.org", value)
    return listed


def build_standards_matcher(standards):
    """NamespaceMatcher for metadata_standards.yaml: all 'urls' match exactly (homepages, registry
    entries ...), identifiers of type namespace and schema also as prefix."""
    matcher = NamespaceMatcher()
    for standard_id, standard in standards.items():
        for identifier in standard.get("identifier") or []:
            if identifier.get("type") in PREFIX_IDENTIFIER_TYPES:
                matcher.add(identifier.get("value"), standard_id, prefix=True)
        for url in standard.get("urls") or []:
            matcher.add(url, standard_id)
    return matcher


class MetadataHelper:
    # built once per metadata standards dict (Preprocessor keeps it for the lifetime of the process)
    _matcher_cache = (None, None)

    def __init__(self):
        self.metadata_unmerged = []

        self.COMMUNITY_METADATA_STANDARDS = Preprocessor.get_metadata_standards()
        cached_standards, matcher = MetadataHelper._matcher_cache
        if cached_standards is not self.COMMUNITY_METADATA_STANDARDS or matcher is None:
            matcher = build_standards_matcher(self.COMMUNITY_METADATA_STANDARDS or {})
            MetadataHelper._matcher_cache = (self.COMMUNITY_METADATA_STANDARDS, matcher)
        self.standards_matcher = matcher
        self.COMMUNITY_METADATA_STANDARDS_NAMES = {
            k: v.get("title") for k, v in self.COMMUNITY_METADATA_STANDARDS.items()
        }

    def match_metadatastandard_by_uri(self, value):
        """NamespaceMatch (value: id of the metadata standard, rule: exact/prefix/pattern) or None"""
        if not value:
            return None
        return self.standards_matcher.match(str(value))

    def lookup_metadatastandard_by_uri(self, value):
        match = self.match_metadatastandard_by_uri(value)
        return match.value if match else None

    def get_metadata_standard_info(self, metadata_standard_id):
        metadata_standard_info = {}
        if metadata_standard_id:
            mstandard = self.COMMUNITY_METADATA_STANDARDS.get(metadata_standard_id)
            type = None
            subject = mstandard.get("field_of_science")
            std_ids = mstandard.get("identifier")
            metadatacatalogids = []
            for stid in std_ids:
                if stid.get("type") == "local":
                    caturi = stid.get("value")
                    if caturi.startswith("msc:"):
                        caturi = "https://rdamsc.bath.ac.uk/msc/" + caturi.split(":")[-1]
                    metadatacatalogids.append(caturi)
            if subject:
                if subject == ["sciences"] or all(elem == "Multidisciplinary" for elem in subject):
                    type = "generic"
                else:
                    type = "disciplinary"
            metadata_standard_info = {
                "id": metadata_standard_id,
                "subject": subject,
                "name": mstandard.get("title"),
                "acronym": mstandard["acronym"],
                "external_ids": std_ids,
                "type": type,
                "catalogue": metadatacatalogids,
                "listed_in": standard_catalogues(std_ids),
            }
        return metadata_standard_info

    def get_metadata_standard_by_uris(self, test_uris):
        metadata_standard_id = None
        if isinstance(test_uris, list):
            for uri in test_uris:
                metadata_standard_id = self.lookup_metadatastandard_by_uri(uri)
                if metadata_standard_id:
                    break
        return metadata_standard_id
