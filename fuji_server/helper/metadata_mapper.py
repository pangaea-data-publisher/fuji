# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

from enum import Enum


class Mapper(Enum):
    def flip_dict(dict_to_flip):
        flipped_dict = {}
        if isinstance(dict_to_flip, dict):
            for dkey, dvalue in dict_to_flip.items():
                if isinstance(dvalue, list):
                    for dval in dvalue:
                        if isinstance(dval, tuple):
                            try:
                                flipped_dict[dval[0]] = (dkey, dval[1])
                            except:
                                pass
                        else:
                            flipped_dict[dval] = dkey
                else:
                    flipped_dict[dvalue] = dkey
        return flipped_dict

    """
    Enum class to Map metadata into reference metadata list, access right code, provenance,
    and metadata sources, e.g., Dublin Core, Open Graph, Microdata, Datacite, ORE Atom, Schema.org, etc.
    """
    ## ============================ CONFIGURATIONS ============================ ##

    # CMMI capability maturity levels
    MATURITY_LEVELS = {0: "incomplete", 1: "initial", 2: "moderate", 3: "advanced"}

    # reference metadata elements (used by FUJI)
    # ['creator','license','related_resources'] --> list type
    # datacite_client --> retrieve re3data records
    # TODO include data types of all reference elements
    REFERENCE_METADATA_LIST = {
        "object_identifier": {"label": "Object Identifier", "sameAs": "http://purl.org/dc/terms/identifier"},
        "creator": {"label": "Creator", "sameAs": "http://purl.org/dc/terms/creator"},
        "title": {"label": "Title", "sameAs": "http://purl.org/dc/terms/title"},
        # TODO: make publisher (list) subproperties: 'url', 'name'...
        "publisher": {"label": "Publisher", "sameAs": "http://purl.org/dc/terms/publisher"},
        "publication_date": {"label": "Publication Date", "sameAs": "http://purl.org/dc/terms/date"},
        "summary": {"label": "Summary", "sameAs": "http://purl.org/dc/terms/abstract"},
        "keywords": {"label": "Keywords", "sameAs": "http://purl.org/dc/terms/subject"},
        # object_content_identifier (list) subproperties: 'url', 'type', 'size'
        "object_content_identifier": {"label": "Content (Data) Identifier", "sameAs": "https://schema.org/contentUrl"},
        "access_level": {"label": "Access Level", "sameAs": "http://purl.org/dc/terms/accessRights"},
        "access_free": {"label": "Free Access", "sameAs": "https://schema.org/isAccessibleForFree"},
        # related_resources (list) subproperties: 'relation_type', 'related_resource'
        "related_resources": {"label": "Related resources", "sameAs": "http://purl.org/dc/terms/related"},
        "provenance_general": {"label": "Provenance", "sameAs": "http://purl.org/dc/terms/provenance"},
        "measured_variable": {"label": "Measured Variable", "sameAs": "https://schema.org/variableMeasured"},
        "contributor": {"label": "Contributor", "sameAs": "http://purl.org/dc/terms/contributor"},
        "license": {"label": "License", "sameAs": "http://purl.org/dc/terms/license"},
        #'file_format_only':{'label':'File Format','sameAs':'http://purl.org/dc/terms/format'},
        "object_type": {"label": "Object Type", "sameAs": "http://purl.org/dc/terms/type"},
        "datacite_client": {"label": "DataCite Client ID", "sameAs": None},
        "modified_date": {"label": "Date Modified", "sameAs": "http://purl.org/dc/terms/modified"},
        "created_date": {"label": "Date Created", "sameAs": "http://purl.org/dc/terms/created"},
        "right_holder": {"label": "License", "sameAs": "http://purl.org/dc/terms/rightsHolder"},
        "object_size": {
            "label": "Object Size",
            "sameAs": "http://purl.org/dc/terms/extent",
        },  # in case metadata describes a single file e.g. zip file => for DC and DataCite
        "object_format": {"label": "Object Format", "sameAs": "http://purl.org/dc/terms/format"},
        "language": {"label": "Language", "sameAs": "http://purl.org/dc/terms/language"},
        # required for Github etc. software FAIR assessment
        "license_path": {"label": "License Path", "sameAs": None},
        "metadata_service": {"label": "Metadata Service", "sameAs": None},
        # spatial coverage (list of text or dict): potential subproperties: 'name' (string or URI), 'coordinates' (list), 'reference' (string or URI). Either name or coordinates MUST be there
        "coverage_spatial": {"label": "Geographical Coverage", "sameAs": "http://purl.org/dc/terms/Location"},
        # temporal coverage (list of text or dict): potential subproperties: 'name', 'date'
        "coverage_temporal": {"label": "Temporal Coverage", "sameAs": None},
    }

    # core metadata elements (FsF-F2-01M)
    REQUIRED_CORE_METADATA = [
        "creator",
        "title",
        "publisher",
        "publication_date",
        "summary",
        "keywords",
        "object_identifier",
        "object_type",
    ]

    ## ============================ METADATA MAPPINGS ============================ ##
    # https://www.dublincore.org/webinars/2015/openaire_guidelines_promoting_repositories_interoperability_and_supporting_open_access_funder_mandates/slides.pdf
    ACCESS_RIGHT_CODES = {
        "c_abf2": "public",
        "c_f1cf": "embargoed",
        "c_16ec": "restricted",
        "c_14cb": "metadataonly",
        "OpenAccess": "public",
        "ClosedAccess": "closed",
        "RestrictedAccess": "restricted",
        "NON_PUBLIC": "restricted",
        "OP_DATPRO": "embargoed",
        "PUBLIC": "public",
        "RESTRICTED": "restricted",
        "SENSITIVE": "restricted",
        "embargoedAccess": "embargoed",
    }

    # https://en.wikipedia.org/wiki/List_of_archive_formats#cite_ref-MIME_type_2-3
    # only consider mime types registered with IANA: https://www.iana.org/assignments/media-types/media-types.xhtml
    ARCHIVE_COMPRESS_MIMETYPES = [
        "application/gzip",
        "application/zstd",
        "application/octet-stream",
        "application/vnd.ms-cab-compressed",
        "application/zip",
        "application/x-gzip",
        "application/x-zip-compressed",
        "application/x-tar",
        "application/tar",
        "application/gtar",
        "application/bzip2",
        "application/xz",
        "application/x-gtar",
        "application/x-compressed-tar",
        "application/x-bzip2",
        "application/x-xz",
        "application/x-7z-compressed",
        "application/vnd.rar",
        "application/x-rar-compressed",
    ]
    HIGHWIRE_MAPPING = {
        "object_identifier": ["citation_arxiv_id", "citation_pmid", "citation_doi", "citation_id"],
        "creator": ["citation_author", "citation_authors"],
        "title": "citation_title",
        "publisher": "citation_publisher",
        "publication_date": ["citation_date", "citation_publication_date"],
        "summary": ["citation_abstract"],
        "keywords": "citation_keywords",
        # links to the content itself: (tag, MIME type) -> {"url": <tag content>, "type": <MIME type>}
        "object_content_identifier": [
            ("citation_pdf_url", "application/pdf"),
            ("citation_fulltext_html_url", "text/html"),
        ],
        "related_resources": ["citation_reference", "citation_collection_id"],
        "object_type": [
            ("citation_inbook_title", "Book"),
            ("citation_conference_title", "ScholarlyArticle"),
            ("citation_dissertation_institution", "Thesis"),
            ("citation_dissertation_name", "Thesis"),
            ("citation_journal_abbrev", "ScholarlyArticle"),
            ("citation_technical_report_institution", "TechArticle"),
            ("citation_technical_report_number", "TechArticle"),
            ("citation_patent_country", "Patent"),
        ],
        "language": "citation_language",
    }

    # EPrints meta tags written by EPrints' Export::Simple plugin: "eprints." + EPrints field name
    EPRINTS_MAPPING = {
        "object_identifier": ["id_number", "official_url"],
        "creator": "creators_name",
        "title": "title",
        "publication_date": ["date", "datestamp"],
        "object_type": "type",
        "publisher": "publisher",
        "summary": "abstract",
        "keywords": "keywords",
        "language": "language",
        # one eprints.document_url per document (MIME type unknown)
        "object_content_identifier": [("document_url", None)],
    }

    # https://www.dublincore.org/specifications/dublin-core/dcmi-terms/
    # dc: rights, dcterm: accessRights, rightsHolder?
    # license: Recommended practice is to identify the license document with a URI. If this is not possible or feasible, a literal value that identifies the license may be provided.
    DC_MAPPING = {
        "object_identifier": "identifier",
        "creator": "creator",
        "title": "title",
        "contributor": "contributor",
        "publisher": "publisher",
        "publication_date": ["date", "available", "issued"],
        "summary": ["abstract", "description"],
        "keywords": "subject",
        "object_type": "type",
        "object_size": "exent",
        "modified_date": "modified",
        "created_date": "created",
        "license": "license",
        #'file_format_only' : 'format',
        "access_level": ["rights", "accessRights"],
        "right_holder": "rightsHolder",
        "date_available": "available",
        "provenance_general": "provenance",
        "related_resources": [
            "relation",
            "source",
            "references",
            "hasVersion",
            "isReferencedBy",
            "isVersionOf",
            "hasVersion",
            "replaces",
            "requires",
            "conformsTo",
            "hasFormat",
            "hasPart",
            "isPartOf",
            "isReplacedBy",
            "isRequiredBy",
        ],
        "language": "language",
        "coverage_spatial": ["coverage", "Location", "spatial"],
        "coverage_temporal": ["coverage", "PeriodOfTime", "Period", "temporal"],
    }

    # https://ogp.me/
    # og:url ->The canonical URL of your object that will be used as its permanent ID in the graph (assume this is fuji:object_indentifier)
    OG_MAPPING = {
        "title": "og:title",
        "object_identifier": "og:url",
        "summary": "og:description",
        "object_type": "og:type",
        "publisher": "og:site_name",
        "language": "og:locale",
    }

    # Schema.org
    # conditionsOfAccess, usageInfo?, isAccessibleForFree
    ## A license document that applies to this content, typically indicated by URL.
    ## actually this mapping is now deprecated and replaced by RDF collector
    SCHEMAORG_MAPPING = (
        '{title: name[*]."@value" || name || headline[*]."@value" || headline, object_type: "@type", '
        'publication_date: datePublished."@value" || datePublished || dateCreated, '
        'modified_date: dateModified."@value" ||dateModified, '
        "creator: creator[?\"@type\" =='Person'].name || creator[?\"@type\" =='Organization'].name || author[*].name || creator[*].name || creator.name || author.name, "
        "creator_first: creator[*].givenName || author[*].givenName || creator.givenName || author.givenName,"
        "creator_last: creator[*].familyName || author[*].familyName || creator.familyName || author.familyName,"
        "contributor: contributor[*].name || contributor[*].familyName, "
        "right_holder: copyrightHolder[*].name || copyrightHolder[*].familyName, "
        "publisher: [publisher.url || provider.url, publisher.name || provider.name || publisher || provider], "
        'license: license."@id" || license[?"@type" ==\'CreativeWork\'].id || license[?"@type" ==\'CreativeWork\'].url || license[?"@type" ==\'CreativeWork\'].name || license, '
        "summary: description || abstract, keywords: keywords, "
        'object_identifier: [((identifier.value || identifier[*].value || identifier || "@id") || (url || url."@id")) , '
        '(sameAs."@id" || sameAs[0]."@id" || sameAs.url || sameAs[0].url || sameAs)][], '
        "access_level: conditionsOfAccess, "
        "access_free:  (isAccessibleForFree || free), "
        "measured_variable: variableMeasured[*].name || variableMeasured , object_size: size,"
        'related_resources: [{related_resource: (isPartOf."@id" || isPartOf[0]."@id" || isPartOf.url || isPartOf[0].url || isPartOf), relation_type: \'isPartOf\'}, '
        '{related_resource: (sameAs."@id" || sameAs[0]."@id" || sameAs.url || sameAs[0].url || sameAs), relation_type: \'sameAs\'},'
        '{related_resource: (includedInDataCatalog."@id" || includedInDataCatalog[0]."@id" || includedInDataCatalog.url || includedInDataCatalog[0].url || includedInDataCatalog.name || includedInDataCatalog[0].name || includedInDataCatalog), relation_type: \'isPartOf\'}, '
        '{related_resource: (subjectOf."@id" || subjectOf[0]."@id" || subjectOf.url ||subjectOf[0].url || subjectOf.name || subjectOf[0].name || subjectOf), relation_type: \'isReferencedBy\'},'
        '{related_resource: (isBasedOn."@id" || isBasedOn[0]."@id" || isBasedOn.url || isBasedOn[0].url || isBasedOn) , relation_type: \'isBasedOn\'} , '
        '{related_resource: "@reverse".isBasedOn[0]."@id" || "@reverse".isBasedOn."@id" || "@reverse".isBasedOn[0].url || isBasedOn , relation_type: \'isBasisFor\'},'
        '{related_resource: (citation."@id" || citation[0]."@id" || citation.url || citation[0].url || citation.name || citation[0].name  || citation), relation_type:\'references\'} ], '
        "object_content_identifier: (distribution[*].{url: (contentUrl || url), type: (encodingFormat || fileFormat), size: (contentSize || fileSize), profile: schemaVersion} || "
        "[distribution.{url: (contentUrl || url), type: (encodingFormat || fileFormat), size: (contentSize || fileSize), profile: schemaVersion}] || "
        "potentialAction[*].{url: (target || url), type: target.additionalType, service: target.urlTemplate}),"
        "language: inLanguage.name || inLanguage.alternateName || inLanguage}"
    )
    # 'related_resources: [{related_resource: isPartOf, relation_type: \'isPartOf\'}, {related_resource: isBasedOn, relation_type: \'isBasedOn\'}], ' \

    # schema.org Microdata as extracted by extruct: {"type": ..., "id": <itemid>, "properties": {...}};
    # nested items (Person, Organization, DataDownload, ...) again have "type" and "properties",
    # repeated properties become lists.
    MICRODATA_MAPPING = (
        "{object_type: type, "
        "title: properties.name || properties.headline, "
        "summary: properties.description || properties.abstract, "
        "publication_date: properties.datePublished || properties.dateCreated, "
        "modified_date: properties.dateModified, "
        "publisher: (properties.publisher.properties.name || properties.publisher[*].properties.name || properties.publisher), "
        "creator: (properties.creator.properties.name || properties.creator[*].properties.name "
        "|| properties.author.properties.name || properties.author[*].properties.name "
        "|| properties.creator || properties.author), "
        "object_identifier: ([(properties.identifier.properties.value || properties.identifier), id, properties.url][?@] || null), "
        "keywords: properties.keywords, "
        "license: (properties.license.properties.url || properties.license.id || properties.license), "
        "access_free: properties.isAccessibleForFree, "
        "object_format: (properties.encodingFormat || properties.fileFormat), "
        "language: (properties.inLanguage.properties.name || properties.inLanguage), "
        "object_content_identifier: ((properties.distribution[*].properties.{url: (contentUrl || url), type: (encodingFormat || fileFormat), size: (contentSize || fileSize)} "
        "|| [properties.distribution.properties.{url: (contentUrl || url), type: (encodingFormat || fileFormat), size: (contentSize || fileSize)}])[?url] || null), "
        "description: properties.text"
        "}"
    )

    # <rightsList><rights>
    DATACITE_JSON_MAPPING = (
        # Covers DataCite JSON as returned by content negotiation / REST API and the kernel-4.2/4.3 JSON schemas
        # (4.2 uses rightsURI/schemeURI, 4.3 and the API rightsUri/schemeUri; publisher is a string up to
        # kernel-4.4 and an object with publisher.name from kernel-4.5)
        # all identifiers of the resource: id (DOI URL in API output), doi, identifiers (kernel-4 JSON) and
        # alternateIdentifiers (API output); duplicates are removed by the collector
        "{object_identifier: [id, doi, identifiers[*].identifier, alternateIdentifiers[*].alternateIdentifier][] "
        "| [?@], "
        "object_type: types.resourceTypeGeneral,  "
        "creator: creators[*].name, creator_first: creators[*].givenName,"
        "creator_last: creators[*].familyName, "
        # kernel >= 4.5: publisher is an object (publisher.name), kernel <= 4.4: plain string
        "publisher: {name: publisher.name || publisher, id: publisher.publisherIdentifier, "
        "url: publisher.publisherIdentifier}, "
        "contributor: contributors[*].name || contributors[*].familyName, "
        "right_holder: contributors[?contributorType == 'RightsHolder'], "
        "title: titles[0].title, keywords: subjects[*].subject, "
        "publication_date: (dates[?dateType == 'Issued'].date | [0]) || (dates[?dateType == 'Available'].date | [0]) "
        "|| to_string(publicationYear), "
        "license: rightsList[*].rightsUri || rightsList[*].rightsURI || rightsList[*].rights ,"
        "summary: descriptions[?descriptionType == 'Abstract'].description || descriptions[0].description, "
        "related_resources: ( relatedIdentifiers[*].{related_resource: relatedIdentifier, relation_type:relationType, scheme_uri: schemeUri || schemeURI}), "
        "datacite_client: clientId, "
        "modified_date: dates[?dateType == 'Updated'].date,"
        "created_date: dates[?dateType == 'Created'].date,"
        "accepted_date: dates[?dateType == 'Accepted'].date,"
        "submitted_date: dates[?dateType == 'Submitted'].date,"
        "object_size:sizes[0], object_format: formats[0], "
        "object_content_identifier: to_array(contentUrl)[*].{url: @}, "
        "access_level: rightsList[*].rightsUri || rightsList[*].rightsURI || rightsList[*].rights, "
        "language: language,"
        "coverage_spatial: geoLocations[*].{box: geoLocationBox, point: geoLocationPoint, "
        "polygon: (geoLocationPolygons || geoLocationPolygon), name: geoLocationPlace}, "
        "coverage_temporal: dates[?dateType == 'Collected'].{dates: date, name: dateInformation}}"
    )
    #'related_resources: relatedIdentifiers[*].[relatedIdentifier,relationType]}'

    # CSL-JSON (citeproc JSON), e.g. from doi.org via content negotiation (DataCite and Crossref flavour).
    # Post-processing in MetaDataCollectorCSL: DOI -> https://doi.org/..., names from family/given/literal,
    # date-parts -> ISO date, JATS markup removed from the abstract, comma separated "keyword" split,
    # CSL type -> resource type.
    CSL_JSON_MAPPING = (
        "{object_identifier: [DOI, URL, resource.primary.URL, id][?@], "
        "title: title, "
        "creator: author[*].{literal: literal, family: family, given: given}, "
        "contributor: [editor, contributor][?@][].{literal: literal, family: family, given: given}, "
        "publisher: publisher, "
        'publication_date: (issued || published)."date-parts"[0], '
        "summary: abstract, "
        "keywords: [keyword, categories, subject][?@], "
        "language: language, "
        "object_type: type, "
        "license: [license[*].URL, copyright][?@][], "
        "object_content_identifier: link[?\"intended-application\" != 'similarity-checking'].{url: URL, "
        'type: "content-type"}}'
    )

    PROVENANCE_MAPPING = {
        "contributor": "prov:wasAttributedTo",
        "creator": "prov:wasAttributedTo",
        "publisher": "prov:wasAttributedTo",
        "right_holder": "prov:wasAttributedTo",
        "created_date": "prov:generatedAtTime",
        "publication_date": "prov:generatedAtTime",
        "accepted_date": "prov:generatedAtTime",
        "submitted_date": "prov:generatedAtTime",
        "modified_date": "prov:generatedAtTime",
        "hasFormat": "prov:alternateOf",
        "isFormatOf": "prov:alternateOf",
        "isVersionOf": "prov:wasRevisionOf",
        "isNewVersionOf": "prov:wasRevisionOf",
        "isReferencedBy": "prov:hadDerivation",
        "isReplacedBy": "prov:wasRevisionOf",
        "References": "prov:wasDerivedFrom",
        "IsDerivedFrom": "prov:wasDerivedFrom",
        "isBasedOn": "prov:hadPrimarySource",
        "hasVersion": "prov:hadRevision",
        "Obsoletes": "prov:wasRevisionOf",
        "Replaces": "prov:wasDerivedFrom",
    }

    GENERIC_SPARQL = """
            PREFIX dct: <http://purl.org/dc/terms/>
            PREFIX dc: <http://purl.org/dc/elements/1.1/>
            PREFIX sdo: <http://schema.org/>
            PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
            SELECT  ?dataset ?object_identifier ?title ?summary ?publisher ?publication_date ?creator ?object_type ?license ?access_level ?keywords ?references ?source ?isVersionOf ?isReferencedBy ?isPartOf ?hasVersion ?replaces ?hasPart ?isReplacedBy ?requires ?isRequiredBy ?language
            WHERE {
            OPTIONAL {?dataset  dct:title|dc:title|sdo:name ?title}
            OPTIONAL {?dataset dct:identifier|dc:identifier|sdo:identifier ?object_identifier}
            OPTIONAL {?dataset  dct:description|dc:description|sdo:abstract ?summary}
            OPTIONAL {?dataset  dct:publisher|dc:publisher|sdo:publisher ?publisher}
            OPTIONAL {?dataset  dct:created|dct:issued|dct:date|dc:created|dc:issued|dc:date|sdo:dateCreated|sdo:datePublished ?publication_date}
            OPTIONAL {?dataset  dct:creator|dc:creator|sdo:author ?creator}
            OPTIONAL {?dataset  dct:type|dc:type|rdf:type ?object_type}
            OPTIONAL {?dataset  dct:license|dc:license|sdo:license ?license}
            OPTIONAL {?dataset  dct:accessRights|dct:rights|dc:rights ?access_level}
            OPTIONAL {?dataset  dct:subject|dc:subject|sdo:keywords ?keywords}
            OPTIONAL {?dataset  dct:references|dc:references ?references}
            OPTIONAL {?dataset  dct:isReferencedBy ?isReferencedBy}
            OPTIONAL {?dataset  dc:source|dct:source ?source}
            OPTIONAL {?dataset  dct:isVersionOf ?isVersionOf}
            OPTIONAL {?dataset  dct:isPartOf|sdo:isPartOf ?isPartOf}
            OPTIONAL {?dataset  dct:hasVersion ?hasVersion}
            OPTIONAL {?dataset  dct:replaces ?replaces}
            OPTIONAL {?dataset  dct:hasPart ?hasPart}
            OPTIONAL {?dataset  dct:requires ?requires}
            OPTIONAL {?dataset  dct:isRequiredBy ?isRequiredBy}
            OPTIONAL {?dataset  dct:language|dc:language|sdo:inLanguage ?language}
            }LIMIT 500
            """

    #################  XML Mappings ###############
    # relations: indicate type using: related_resource_[opional relation type] alternative: define a list 'related_resource_type'
    # content identifiers: object_content_identifier_url, object_content_identifier_size, object_content_identifier_type (should have same length)
    # otherwise take a look at the ISO/GCMD mapping
    # attributes: must be indicated like this: tag@@attribute

    XML_MAPPING_DUBLIN_CORE = {
        "title": {"path": "./{*}title"},
        "creator": {"path": "./{*}creator"},
        "contributor": {"path": "./{*}contributor"},
        "keywords": {"path": "./{*}subject"},
        "summary": {"path": "./{*}description"},
        "publisher": {"path": "./{*}publisher"},
        "publication_date": {"path": ["./{*}date", "./{*}available", "./{*}issued"]},
        "created_date": {"path": "./{*}created"},
        "object_identifier": {"path": "./{*}identifier"},
        "related_resource": {
            "path": [
                "./{*}related",
                "./{*}source",
                "./{*}references",
                "./{*}hasVersion",
                "./{*}isReferencedBy",
                "./{*}isVersionOf",
                "./{*}hasVersion",
                "./{*}replaces",
                "./{*}requires",
                "./{*}conformsTo",
                "./{*}hasFormat",
                "./{*}hasPart",
                "./{*}isPartOf",
                "./{*}isReplacedBy",
                "./{*}isRequiredBy",
            ]
        },
        "license": {"path": "./{*}license"},
        "access_level": {"path": ["./{*}rights", "./{*}accessRights"]},
        "object_type": {"path": "./{*}type"},
        "object_size": {"path": "./{*}extent"},
        "object_format": {"path": "./{*}format"},
        "provenance_general": {"path": "./{*}provenance"},
        "language": {"path": "./{*}language"},
    }

    XML_MAPPING_DATACITE = {
        "title": {"path": "./{*}titles/{*}title"},
        "creator": {"path": "./{*}creators/{*}creator/{*}creatorName"},
        "contributor": {"path": "./{*}contributors/{*}contributorName"},
        "publication_date": {"path": "./{*}publicationYear"},
        "keywords": {"path": "./{*}subjects/{*}subject"},
        "object_identifier": {"path": "./{*}identifier"},
        "publisher_name": {"path": "./{*}publisher"},
        "publisher_url": {"path": "./{*}publisher@@publisherIdentifier"},
        "summary": {"path": "./{*}descriptions/{*}description"},
        "object_type": {"path": "./{*}resourceType@@resourceTypeGeneral"},
        "object_size": {"path": "./{*}sizes/{*}size"},
        "object_format": {"path": "./{*}formats/{*}format"},
        "related_resource": {"path": "./{*}relatedIdentifiers/{*}relatedIdentifier"},
        "related_resource_type": {"path": "./{*}relatedIdentifiers/{*}relatedIdentifier@@relationType"},
        "license": {"path": ["./{*}rightsList/{*}rights", "./{*}rightsList/{*}rights@@rightsURI"]},
        "access_level": {"path": ["./{*}rightsList/{*}rights", "./{*}rightsList/{*}rights@@rightsURI"]},
        "language": {"path": "./{*}language"},
        "coverage_spatial_coordinates": {
            "path": [
                "./{*}geoLocations/{*}geoLocation/{*}geoLocationPoint",
                "./{*}geoLocations/{*}geoLocation/{*}geoLocationBox",
                "./{*}geoLocations/{*}geoLocation/{*}geoLocationPolygon",
            ]
        },
        "coverage_spatial_name": {"path": "./{*}geoLocations/{*}geoLocation/{*}geoLocationPlace"},
        "coverage_temporal_dates": {"path": "./{*}dates/{*}date[@dateType='Collected']"},
    }

    XML_MAPPING_METS = {
        "publisher": {"path": './{*}metsHdr/{*}agent[@ROLE="CREATOR"]/{*}name'},
        "object_content_identifier_url": {"path": "./{*}fileSec/{*}fileGrp/{*}file/{*}FLocat@@xlink:href"},
        "object_content_identifier_type": {"path": "./{*}fileSec/{*}fileGrp/{*}file@@MIMETYPE"},
    }

    XML_MAPPING_MODS = {
        "title": {"path": "./{*}titleInfo/{*}title"},
        "creator": {
            "path": [
                "./{*}name/{*}role[{*}roleTerm='Creator']/../{*}namePart[1]",
                "./{*}name/{*}role[{*}roleTerm='Author']/../{*}namePart[1]",
            ]
        },
        "publisher": {"path": "./{*}originInfo/{*}publisher"},
        "object_identifier": {"path": "./{*}identifier"},
        # dateIssued is the publication date in MODS, dateCreated the creation of the resource
        "publication_date": {
            "path": [
                "./{*}originInfo/{*}dateIssued[@keyDate='yes']",
                "./{*}originInfo/{*}dateIssued",
                "./{*}originInfo/{*}dateCreated",
            ],
            "first_match": True,
        },
        "related_resource": {
            "path": ["./{*}relatedItem/{*}recordInfo/{*}recordIdentifier", "./{*}relatedItem/{*}identifier"]
        },
        "related_resource_type": {"path": ["./{*}relatedItem@@type", "./{*}relatedItem@@type"]},
        "keywords": {"path": "./{*}subject/{*}topic"},
        "summary": {"path": "./{*}abstract"},
        "object_type": {"path": ["./{*}typeOfResource", "./{*}genre"]},
        # accessCondition types as recommended by LoC: "restriction on access", "use and reproduction"
        # (camelCase variants from MODS < 3.4)
        "access_level": {
            "path": [
                "./{*}accessCondition[@type='restriction on access']@@xlink:href",
                "./{*}accessCondition[@type='restriction on access']",
                "./{*}accessCondition[@type='restrictionOnAccess']",
            ],
            "first_match": True,
        },
        "license": {
            "path": [
                "./{*}accessCondition[@type='use and reproduction']@@xlink:href",
                "./{*}accessCondition[@type='use and reproduction']",
                "./{*}accessCondition[@type='useAndReproduction']",
            ],
            "first_match": True,
        },
        "language": {"path": "./{*}language/{*}languageTerm"},
        # direct links to the data ("raw object"), not to the landing page ("object in context")
        "object_content_identifier_url": {"path": "./{*}location/{*}url[@access='raw object']"},
    }

    XML_MAPPING_EML = {
        "title": {"path": "./{*}dataset/{*}title"},
        "object_identifier": {"path": ["./{*}dataset/{*}alternateIdentifier", ".//@@packageId"]},
        # EML ResponsibleParty: any combination of individualName (surName mandatory, givenName optional),
        # organizationName and positionName. Persons and organisations are collected (a person with an
        # organisation in the same creator element yields both), positionName is a role, not a name.
        "creator": {
            "path": ["./{*}dataset/{*}creator/{*}individualName", "./{*}dataset/{*}creator/{*}organizationName"]
        },
        "contributor": {
            "path": [
                "./{*}dataset/{*}associatedParty/{*}individualName",
                "./{*}dataset/{*}associatedParty/{*}organizationName",
            ]
        },
        "publication_date": {"path": "./{*}dataset/{*}pubDate"},
        "keywords": {"path": "./{*}dataset/{*}keywordSet/{*}keyword"},
        "summary": {"path": "./{*}dataset/{*}abstract/{*}para"},
        "publisher_name": {
            "path": [
                "./{*}dataset/{*}publisher/{*}organizationName",
                "./{*}dataset/{*}metadataProvider/{*}organizationName",
            ],
            "first_match": True,
        },
        "publisher_url": {
            "path": ["./{*}dataset/{*}publisher/{*}onlineUrl", "./{*}dataset/{*}metadataProvider/{*}onlineUrl"],
            "first_match": True,
        },
        "measured_variable": {"path": ".//{*}additionalMetadata/{*}metadata/{*}variableName"},
        "license": {
            "path": [
                "./{*}dataset/{*}intellectualRights/{*}para",
                "{*}dataset/{*}intellectualRights/{*}section/{*}para/{*}value",
            ]
        },
        "object_content_identifier_url": {
            "path": [
                "./{*}dataset//{*}physical/{*}distribution/{*}online/{*}url",
                ".//{*}dataset/{*}distribution/{*}online/{*}url",
            ]
        },
        "object_content_identifier_size": {
            "path": ["./{*}dataset//{*}physical/{*}distribution/{*}online/{*}size", "./{*}dataset//{*}physical/{*}size"]
        },
        "language": {"path": "./{*}dataset/{*}language"},
        "coverage_spatial_coordinates": {
            "path": "./{*}dataset/{*}coverage/{*}geographicCoverage/{*}boundingCoordinates"
        },
        "coverage_spatial_name": {"path": "./{*}dataset/{*}coverage/{*}geographicCoverage/{*}geographicDescription"},
        "coverage_temporal_dates": {
            "path": [
                "./{*}dataset/{*}coverage/{*}temporalCoverage/{*}singleDateTime",
                "./{*}dataset/{*}coverage/{*}temporalCoverage/{*}rangeOfDates",
            ]
        },
        # citations: identifier in alternateIdentifier (an id attribute is rarely given)
        "related_resource_isReferencedBy": {
            "path": ["./{*}dataset/{*}usageCitation/{*}alternateIdentifier", "./{*}dataset/{*}usageCitation@@id"]
        },
        "related_resource_references": {
            "path": [
                "./{*}dataset/{*}literatureCited/{*}citation/{*}alternateIdentifier",
                "./{*}dataset/{*}referencePublication/{*}alternateIdentifier",
                "./{*}dataset/{*}literatureCited/{*}citation@@id",
                "./{*}dataset/{*}literatureCited@@id",
                "./{*}dataset/{*}referencePublication@@id",
            ]
        },
    }
    # CLARIN CMDI
    # check https://office.clarin.eu/v/CE-2016-0880-CMDI_12_specification.pdf
    # most metadata starts at "Components" but depends on many, many separate specs (profiles & components)
    # more than CLARIN 150 profiles are listed here: https://curation.clarin.eu/profile
    # see also https://aclanthology.org/L16-1395.pdf the authors conclude: 'The framework character of CMDI prevents us from defining a general mapping of CMDI-based metadata to bibliographic standards such as DC'
    # This mapping therefore is a simplification and will only check the most widely used metadata components
    # Used here: Clarin core components mappings: https://github.com/clarin-eric/VLO-mapping/blob/master/mapping/facetConcepts.xml
    # CMDI: path lists cover different component profiles and are alternatives in order of preference
    # (first_match); the Header (MdCreator, MdCreationDate, ...) describes the metadata record and is the last resort
    XML_MAPPING_CMD = {
        "object_identifier": {"path": [".//{*}Header/{*}MdSelfLink"]},
        "object_type": {
            "path": [
                ".//{*}Components//{*}OLAC-DcmiTerms/{*}type",
                ".//{*}Components//{*}DcmiTerms/{*}type",
                ".//{*}Components//{*}ResourceType/{*}label",
                ".//{*}Components//{*}dataInfo/{*}type",
                ".//{*}Components/*[1]/{*}type",
                "./{*}Header/{*}MdProfile",
            ],
            "first_match": True,
        },
        "title": {
            "path": [
                ".//{*}Components//{*}OLAC-DcmiTerms/{*}title",
                ".//{*}Components//{*}DcmiTerms/{*}title",
                ".//{*}Components//{*}teiHeader/{*}titleStmt/{*}title",
                ".//{*}Components//{*}bibliographicInfo/{*}titles/{*}title",
                ".//{*}Components//{*}DataCiteRecord/{*}TitleInfo/{*}title",
                ".//{*}Components/*[1]/{*}Title",  # first child of compoments => MPI lat-corpus, lat-session
                ".//{*}Components/*[1]/{*}title",
            ],
            "first_match": True,
        },
        "summary": {
            "path": [
                ".//{*}Components//{*}OLAC-DcmiTerms/{*}description",
                ".//{*}Components//{*}DcmiTerms/{*}description",
                ".//{*}Components//{*}teiHeader/{*}profileDesc/{*}abstract",
                ".//{*}Components//{*}dataInfo/{*}description",
                ".//{*}Components//{*}DataCiteRecord/{*}Description/{*}description",
                ".//{*}Components/*[1]/{*}descriptions/{*}Description",  # MPI lat-corpus, lat-session
                ".//{*}Components/*[1]/{*}description",
                ".//{*}Components/*[1]/{*}Description",
            ],
            "first_match": True,
        },
        "keywords": {
            "path": [
                ".//{*}Components//{*}OLAC-DcmiTerms/{*}subject",
                ".//{*}Components//{*}DcmiTerms/{*}subject",
                ".//{*}Components//{*}DataCiteRecord/{*}Subject/{*}label",
                ".//{*}Components//{*}teiHeader/{*}profileDesc/{*}textClass/{*}classCode",
                ".//{*}Components//{*}dataInfo/{*}keywords/{*}keyword",
                ".//{*}Components//{*}Keyword/{*}label",
                ".//{*}Components/*[1]/{*}Content/{*}Genre",
                ".//{*}Components/*[1]/{*}Content/{*}SubGenre",
                ".//{*}Components/*[1]/{*}Keys/{*}Key",
                ".//{*}Components/*[1]/{*}subject",
                ".//{*}Components/*[1]/{*}keyword",
                ".//{*}Components/*[1]/{*}Subject",
            ]
        },
        "publication_date": {
            "path": [
                ".//{*}Components//{*}OLAC-DcmiTerms/{*}date",
                ".//{*}Components//{*}DcmiTerms/{*}date",
                ".//{*}Components//{*}DataCiteRecord/{*}ProvenanceInfo/{*}Creation//{*}date",
                ".//{*}Components//{*}teiHeader/{*}fileDesc/{*}publicationStmt/{*}date",
                ".//{*}Components//bibliographicInfo/{*}dates/{*}dateIssued",
                ".//{*}Components/*[1]/{*}date",
                ".//{*}Components/*[1]/{*}Date",
                ".//{*}Components/*[1]/{*}issued",
                "./{*}Header/{*}MdCreationDate",
            ],
            "first_match": True,
        },
        "creator": {
            "path": [
                ".//{*}Components//{*}OLAC-DcmiTerms/{*}creator",
                ".//{*}Components//{*}DcmiTerms/{*}creator",
                ".//{*}Components//{*}DataCiteRecord/{*}Creator/{*}label",
                ".//{*}Components//{*}teiHeader/{*}fileDesc/{*}titleStmt/{*}author",
                ".//{*}Components//bibliographicInfo/{*}authors/{*}author",
                ".//{*}Components/*[1]/{*}creator",
                ".//{*}Components/*[1]/{*}Creator",
                "./{*}Header/{*}MdCreator",
            ],
            "first_match": True,
        },
        "publisher": {
            "path": [
                ".//{*}Components//{*}OLAC-DcmiTerms/{*}publisher",
                ".//{*}Components//{*}DcmiTerms/{*}publisher",
                ".//{*}Components//{*}DataCiteRecord/{*}Publisher/{*}name",
                ".//{*}Components//{*}teiHeader/{*}fileDesc/{*}publicationStmt/{*}publisher",
                ".//{*}Components//bibliographicInfo/{*}publishers/{*}publisher",
                ".//{*}Components/*[1]/{*}publisher",
                ".//{*}Components/*[1]/{*}Publisher",
                "./{*}Header/{*}MdCollectionDisplayName",
            ],
            "first_match": True,
        },
        # ResourceProxyList is also referring to related metadata etc.
        # Valid resource types are resource, landingpage, metadata, searchpage
        # its content only if resource type = Resource
        # TODO: make sure self-references (landing page == content) are avoided
        # its partOf in case resource type = metadata
        "object_content_identifier_url": {
            "path": [
                "./{*}Resources/{*}ResourceProxyList/{*}ResourceProxy[{*}ResourceType='Resource']/{*}ResourceRef",
                # ".//{*}Components/*[1]/MediaFile@@cmd:ref"
            ]
        },
        "object_content_identifier_type": {
            "path": [
                "./{*}Resources/{*}ResourceProxyList/{*}ResourceProxy[{*}ResourceType='Resource']/{*}ResourceType@@mimetype"
            ]
        },
        "license": {
            "path": [
                ".//{*}Components//{*}OLAC-DcmiTerms/{*}license",
                ".//{*}Components//{*}DcmiTerms/{*}license",
                ".//{*}Components//{*}DataCiteRecord/{*}Licence",  # label, identifier or
                ".//{*}Components//{*}teiHeader/{*}fileDesc/{*}publicationStmt/{*}availability/{*}licence",
                ".//{*}Components/*[1]/{*}licenseInfo/{*}license",
                ".//{*}Components/*[1]/{*}license",
                ".//{*}Components/*[1]/{*}licence",
                ".//{*}Components/*[1]/{*}License",
                ".//{*}Components//{*}licenceInfo//{*}licenceURL",
                ".//{*}Components//{*}licenceInfo//{*}licenceName",
                ".//{*}Components//{*}licenceInfo//{*}licenceFamily",
            ],
            "first_match": True,
        },
        "access_level": {
            "path": [
                ".//{*}Components//{*}OLAC-DcmiTerms/{*}rights",
                ".//{*}Components//{*}DcmiTerms/{*}rights",
                ".//{*}Components//{*}DataCiteRecord/{*}AccessInfo/{*}accessRights",
                ".//{*}Components//{*}teiHeader/{*}fileDesc/{*}publicationStmt/{*}availability@@status",
                ".//{*}Components//{*}Access/{*}Availability",
                ".//{*}Components/*[1]/{*}rights",
                ".//{*}Components/*[1]/{*}Rights",
                ".//{*}Components//{*}AccessInfo/{*}condition",
            ],
            "first_match": True,
        },
        "language": {
            "path": [
                ".//{*}Components//{*}OLAC-DcmiTerms/{*}language",
                ".//{*}Components//{*}OLAC-DcmiTerms/{*}subject@@olac-language",
                ".//{*}Components//{*}DcmiTerms/{*}language",
                ".//{*}Components//{*}teiHeader/{*}profileDesc/{*}langUsage/{*}language",
                ".//{*}Components//{*}dataInfo/{*}languages/{*}language",
                ".//{*}Components/*[1]/{*}Content/{*}Content_Languages/{*}Content_Language",  # MPI lat-corpus, lat-session
                ".//{*}Components/*[1]/{*}language",
                ".//{*}Components//{*}Language/{*}code",
            ]
        },
        "related_resource_isPartOf": {"path": [".//{*}Resources//{*}IsPartOf"]},
        "related_resource_hasPart": {
            "path": ["./{*}Resources/{*}ResourceProxyList/{*}ResourceProxy[{*}ResourceType='Metadata']/{*}ResourceRef"]
        },
    }
    """
    local standard? dda.dk/metadata/1.0.0 see: http://dda.dk/search-technical-information/schema/MetaDataSchema.xsd
    XML_MAPPING_DDA_DK_STUDY ={
        'object_identifier': {
            'path': './{*}PIDs/{*}PID/{*}ID'
        },
        'title': {
            'path': './{*}Titles/{*}Title'
        },
        'creator':{
            'path': './{*}PrincipalInvestigators/{*}PrincipalInvestigator'
        },
        'publication_date': {
            'path': './{*}StudyPublicationDate'
        },
        'access_level': {
            'path':'./{*}Access/{*}Condition'
        },
        'publisher': {
            'path': './{*}Archive'
        },
        'summary': {
            'path':"./{*}StudyDescriptions/{*}StudyDescription[{*}Type='Abstract']"
        },
        'keywords': {
            'path':['./{*}TopicalCoverage/{*}Subjects/{*}Subject', './{*}TopicalCoverage/{*}Keywords/{*}Keyword']
        }

    }
    """
    XML_MAPPING_DDI_STUDYUNIT = {
        "title": {"path": ".//{*}StudyUnit/{*}Citation/{*}Title"},
        "creator": {"path": ".//{*}StudyUnit/{*}Citation/{*}Creator"},
        # InternationalIdentifier = IdentifierContent + ManagingAgency (e.g. DOI, URN, URL)
        "object_identifier": {
            "path": [
                ".//{*}StudyUnit/{*}Citation/{*}InternationalIdentifier/{*}IdentifierContent",
                ".//{*}StudyUnit/{*}Citation/{*}InternationalIdentifier",
            ],
            "first_match": True,
        },
        "language": {
            "path": [
                ".//{*}StudyUnit/{*}Citation/{*}Language",
                ".//{*}StudyUnit/{*}Citation/{*}Title/{*}String@@xml:lang",
            ],
            "first_match": True,
        },
        "publisher": {"path": ".//{*}StudyUnit/{*}Citation/{*}Publisher"},
        "publication_date": {"path": ".//{*}StudyUnit/{*}Citation/{*}PublicationDate"},
        "summary": {"path": ".//{*}StudyUnit/{*}Abstract"},
        "keywords": {"path": ".//{*}StudyUnit/{*}Coverage/{*}TopicalCoverage/{*}Subject"},
        "access_level": {"path": ".//{*}AccessConditions"},
        "related_resource": {"path": ".//{*}StudyUnit/{*}RelatedOtherMaterialReference"},
        "related_resource_hasVersion": {"path": ".//{*}StudyUnit/{*}Version"},
        "related_resource_isBasedOn": {"path": ".//{*}StudyUnit/{*}BasedOnObject"},
        "measured_variable": {"path": ".//{*}StudyUnit/{*}LogicalProduct/{*}VariableScheme/{*}Variable/{*}Label"},
        "object_content_identifier_url": {
            "path": [
                ".//{*}StudyUnit/{*}PhysicalInstance/{*}DataFileIdentification/{*}URI",
                ".//{*}StudyUnit/{*}PhysicalInstance/{*}DataFileIdentification/{*}DataFileURI",
            ]
        },
        "object_content_identifier_size": {
            "path": ".//{*}StudyUnit/{*}PhysicalInstance/{*}DataFileIdentification/{*}SizeInBytes"
        },
        "object_type": {"path": ".//{*}StudyUnit/{*}KindOfData"},
    }

    XML_MAPPING_DDI_CODEBOOK = {
        "title": {"path": "./{*}stdyDscr/{*}citation/{*}titlStmt/{*}titl"},
        "creator": {"path": "./{*}stdyDscr/{*}citation/{*}rspStmt/{*}AuthEnty"},
        "keywords": {
            "path": [
                "./{*}stdyDscr/{*}stdyInfo/{*}subject/{*}keyword",
                "./{*}stdyDscr/{*}stdyInfo/{*}subject/{*}topcClas",
            ]
        },
        "summary": {"path": "./{*}stdyDscr/{*}stdyInfo/{*}abstract"},
        # distributor of the study first; docDscr/producer produced the DDI document
        "publisher": {
            "path": [
                "./{*}stdyDscr/{*}citation/{*}distStmt/{*}distrbtr",
                "./{*}stdyDscr/{*}citation/{*}prodStmt/{*}producer",
                "./{*}docDscr/{*}citation/{*}prodStmt/{*}producer",
            ],
            "first_match": True,
        },
        # study citation first (distribution = publication, then production); docDscr describes the DDI document
        "publication_date": {
            "path": [
                "./{*}stdyDscr/{*}citation/{*}distStmt/{*}distDate@@date",
                "./{*}stdyDscr/{*}citation/{*}distStmt/{*}distDate",
                "./{*}stdyDscr/{*}citation/{*}prodStmt/{*}prodDate@@date",
                "./{*}stdyDscr/{*}citation/{*}prodStmt/{*}prodDate",
                "./{*}docDscr/{*}citation/{*}prodStmt/{*}prodDate@@date",
            ],
            "first_match": True,
        },
        "object_identifier": {
            "path": [
                "./{*}stdyDscr/{*}dataAccs/{*}setAvail/{*}accsPlac@@URI",
                "./{*}docDscr/{*}citation/{*}titlStmt/{*}IDNo",
                "./{*}docDscr/{*}citation/{*}holdings@@URI",
                "./{*}stdyDscr/{*}citation/{*}titlStmt/{*}IDNo",
            ]
        },
        "related_resource": {
            "path": ["./{*}stdyDscr/{*}method/{*}dataColl/{*}sources", "./{*}stdyDscr/{*}othrStdyMat/*"]
        },
        "related_resource_hasVersion": {
            "path": ["./{*}docDscr/{*}citation/{*}verStmt", "./{*}stdyDscr/{*}citation/{*}verStmt"]
        },
        "related_resource_isPartOf": {
            "path": [
                "./{*}docDscr/{*}citation/{*}serStmt/{*}serName",
                "./{*}stdyDscr/{*}citation/{*}serStmt/{*}serName",
            ]
        },
        "license": {
            "path": [
                "./{*}docDscr/{*}citation/{*}prodStmt/{*}copyright",
                "./{*}stdyDscr/{*}citation/{*}prodStmt/{*}copyright",
            ]
        },
        "object_type": {"path": "./{*}stdyDscr/{*}stdyInfo/{*}sumDscr/{*}dataKind"},
        "access_level": {
            "path": ["./{*}stdyDscr/{*}dataAccs/{*}setAvail/{*}avlStatus", "./{*}stdyDscr/{*}dataAccs/{*}useStmt/*"]
        },
        # fileName is often just a file name, use it only if there is no URI
        "object_content_identifier_url": {
            "path": [".//{*}fileDscr@@URI", ".//{*}fileDscr/{*}fileTxt/{*}fileName"],
            "first_match": True,
        },
        "object_content_identifier_type": {"path": ".//{*}fileDscr/{*}fileTxt/{*}fileType"},
        "measured_variable": {"path": "./{*}dataDscr/{*}var@@name"},
        "language": {
            "path": [
                ".@@xml:lang",
                "./{*}stdyDscr/{*}citation/{*}titlStmt/{*}titl@@xml:lang",
                ".//{*}stdyInfo@@xml:lang",
            ],
            "first_match": True,
        },
        # https://ddialliance.org/Specification/DDI-Codebook/2.1/DTD/Documentation/version2-1-all.html#2.0
        "coverage_spatial_name": {"path": "./{*}stdyDscr/{*}stdyInfo/{*}sumDscr/{*}geogCover"},
        "coverage_spatial_coordinates": {"path": "./{*}stdyDscr/{*}stdyInfo/{*}sumDscr/{*}geoBndBox"},
        # time period covered by the data (timePrd); the collection dates (collDate) only as fallback
        "coverage_temporal_dates": {
            "path": [
                "./{*}stdyDscr/{*}stdyInfo/{*}sumDscr/{*}timePrd@@date",
                "./{*}stdyDscr/{*}stdyInfo/{*}sumDscr/{*}collDate@@date",
            ],
            "first_match": True,
        },
    }
    # GCMD DIF 10.x (https://git.earthdata.nasa.gov/projects/EMFD/repos/dif-schemas), with DIF 9 fallbacks
    XML_MAPPING_DIF = {
        "object_identifier": {"path": "./{*}Dataset_Citation/{*}Persistent_Identifier/{*}Identifier"},
        "title": {"path": ["./{*}Dataset_Citation/{*}Dataset_Title", "./{*}Entry_Title"], "first_match": True},
        "publication_date": {"path": "./{*}Dataset_Citation/{*}Dataset_Release_Date"},
        "creator": {"path": "./{*}Dataset_Citation/{*}Dataset_Creator"},
        "summary": {"path": ["./{*}Summary/{*}Abstract", "./{*}Summary"], "first_match": True},
        "publisher": {
            "path": [
                "./{*}Dataset_Citation/{*}Dataset_Publisher",
                "./{*}Organization[{*}Organization_Type='DISTRIBUTOR']/{*}Organization_Name/{*}Long_Name",
                "./{*}Organization[{*}Organization_Type='DISTRIBUTOR']/{*}Organization_Name/{*}Short_Name",
                "./{*}Data_Center/{*}Data_Center_Name/{*}Long_Name",
                "./{*}Data_Center/{*}Data_Center_Name/{*}Short_Name",
            ],
            "first_match": True,
        },
        "keywords": {
            "path": [
                "./{*}Science_Keywords/{*}Category",
                "./{*}Science_Keywords/{*}Topic",
                "./{*}Science_Keywords/{*}Term",
                "./{*}Science_Keywords/{*}Variable_Level_1",
                "./{*}Science_Keywords/{*}Variable_Level_2",
                "./{*}Science_Keywords/{*}Variable_Level_3",
                "./{*}Ancillary_Keyword",
                # DIF 9
                "./{*}Parameters/{*}Category",
                "./{*}Parameters/{*}Topic",
                "./{*}Parameters/{*}Term",
                "./{*}Parameters/{*}Variable_Level_1",
                "./{*}Keyword",
            ]
        },
        "language": {"path": "./{*}Dataset_Language"},
        # DIF 10.3+: Use_Constraints/License_URL and License_Text; DIF 9 - 10.2: Use_Constraints is plain text
        "license": {
            "path": [
                "./{*}Use_Constraints/{*}License_URL/{*}URL",
                "./{*}Use_Constraints/{*}License_Text",
                "./{*}Use_Constraints",
            ],
            "first_match": True,
        },
        "access_level": {
            "path": ["./{*}Access_Constraints/{*}Description", "./{*}Access_Constraints"],
            "first_match": True,
        },
        # data links: Related_URL with URL_Content_Type/Type 'GET DATA'
        "object_content_identifier": {
            "path": "./{*}Related_URL/{*}URL_Content_Type[{*}Type='GET DATA']/..",
            "subpath": {"url": "{*}URL", "type": "{*}Mime_Type"},
        },
        "object_size": {"path": "./{*}Distribution/{*}Distribution_Size"},
        "object_format": {"path": "./{*}Distribution/{*}Distribution_Format"},
        "measured_variable": {"path": "./{*}Science_Keywords/{*}Detailed_Variable"},
        "related_resource": {"path": "./{*}Related_URL/{*}URL"},
        "related_resource_type": {"path": "./{*}Related_URL/{*}Type"},
        "related_resource_hasVersion": {"path": "./{*}Dataset_Citation/{*}Version"},
    }

    # https://github.com/INSPIRE-MIF/gp-data-service-linking-simplification/blob/main/proposals/JRC/Consolidated_proposal.md
    XML_MAPPING_GCMD_ISO = {
        "title": {
            "path": [
                "./{*}identificationInfo//{*}citation/{*}CI_Citation/{*}title/{*}CharacterString",
                "./{*}identificationInfo//{*}citation/{*}CI_Citation/{*}title",
            ]
        },
        "publication_date": {
            "path": [
                "./{*}identificationInfo//{*}citation/{*}CI_Citation/{*}date/{*}CI_Date/{*}date/{*}DateTime",
                "./{*}identificationInfo//{*}citation/{*}CI_Citation/{*}date/{*}CI_Date/{*}date",
            ]
        },
        "object_identifier": {
            "path": [
                "./{*}identificationInfo//{*}citation/{*}CI_Citation/{*}identifier/{*}MD_Identifier/{*}code/{*}CharacterString",
                "./{*}dataSetURI/{*}CharacterString",
            ]
        },
        "creator": {
            "path": [
                "./{*}identificationInfo//{*}citation/{*}CI_Citation/{*}citedResponsibleParty/{*}CI_ResponsibleParty/{*}individualName/{*}CharacterString",
                "./{*}identificationInfo//{*}citation/{*}CI_Citation/{*}citedResponsibleParty/{*}CI_ResponsibleParty/{*}individualName/",
                "./{*}identificationInfo//{*}pointOfContact/{*}CI_Responsibility//{*}CI_RoleCode[@codeListValue='pointOfContact']/../../{*}party//{*}name",
                "./{*}identificationInfo//{*}pointOfContact/{*}CI_Responsibility//{*}CI_RoleCode[@codeListValue='author']/../../{*}party//{*}name",
                # ISO 19115-3: cited responsible parties with a creator role (CI_Individual or CI_Organisation)
                "./{*}identificationInfo//{*}citation/{*}CI_Citation/{*}citedResponsibleParty/{*}CI_Responsibility/{*}role/{*}CI_RoleCode[@codeListValue='author']/../../{*}party/*/{*}name/{*}CharacterString",
                "./{*}identificationInfo//{*}citation/{*}CI_Citation/{*}citedResponsibleParty/{*}CI_Responsibility/{*}role/{*}CI_RoleCode[@codeListValue='originator']/../../{*}party/*/{*}name/{*}CharacterString",
                "./{*}identificationInfo//{*}citation/{*}CI_Citation/{*}citedResponsibleParty/{*}CI_Responsibility/{*}role/{*}CI_RoleCode[@codeListValue='principalInvestigator']/../../{*}party/*/{*}name/{*}CharacterString",
            ]
        },
        "summary": {"path": "./{*}identificationInfo//{*}abstract"},
        "keywords": {
            "path": [
                "./{*}identificationInfo//{*}descriptiveKeywords/{*}MD_Keywords/{*}keyword/{*}CharacterString",
                "./{*}identificationInfo//{*}topicCategory/{*}MD_TopicCategoryCode",
                "./{*}identificationInfo//{*}descriptiveKeywords/{*}MD_Keywords/{*}keyword",
            ]
        },
        "publisher": {
            "path": [
                "./{*}contact/{*}CI_ResponsibleParty/{*}role[{*}CI_RoleCode='pointOfContact']/../{*}organisationName/{*}CharacterString",
                "./{*}contact/{*}CI_ResponsibleParty/{*}role[{*}CI_RoleCode='publisher']/../{*}organisationName/{*}CharacterString",
                "./{*}contact/{*}CI_ResponsibleParty/{*}role[{*}CI_RoleCode='pointOfContact']/../{*}contactInfo//{*}URL",
                "./{*}contact/{*}CI_ResponsibleParty/{*}role[{*}CI_RoleCode='publisher']/../{*}contactInfo//{*}URL",
                "./{*}identificationInfo//{*}pointOfContact/{*}CI_Responsibility//{*}CI_RoleCode[@codeListValue='custodian']/../../{*}party//{*}name",
                "./{*}identificationInfo//{*}pointOfContact/{*}CI_Responsibility//{*}CI_RoleCode[@codeListValue='publisher']/../../{*}party//{*}name",
            ]
        },
        "object_type": {
            "path": [
                "./{*}hierarchyLevel/{*}MD_ScopeCode",
                # ISO 19115-3
                "./{*}metadataScope/{*}MD_MetadataScope/{*}resourceScope/{*}MD_ScopeCode@@codeListValue",
                "./{*}identificationInfo//{*}spatialRepresentationType/{*}MD_SpatialRepresentationTypeCode",
            ]
        },
        "object_content_identifier": {
            "path": [
                "./{*}distributionInfo/{*}MD_Distribution//{*}CI_OnlineResource",
                "./{*}distributionInfo/{*}MD_Distribution/{*}transferOptions/{*}MD_DigitalTransferOptions/{*}onLine/{*}CI_OnlineResource",
            ],
            "subpath": [
                {
                    # ISO 19139: linkage/gmd:URL, ISO 19115-3: linkage/gco:CharacterString
                    "url": "{*}linkage/*",
                    # https: // wiki.esipfed.org / Documenting_Online_Resources in INSPIRE compatible records this looks different and a controlled vocab is used
                    "type": "{*}applicationProfile/{*}Anchor@@xlink:href",
                    "service": "{*}protocol/{*}Anchor@@xlink:href",
                },
                {
                    "url": "{*}linkage/*",
                    "type": "{*}applicationProfile/{*}Anchor@@xlink:href",
                    "service": "{*}protocol/{*}Anchor@@xlink:href",
                },
            ],
        },
        "measured_variable": {
            "path": [
                "./{*}contentInfo/{*}MD_CoverageDescription/{*}attributeDescription/{*}RecordType",
                # https://wiki.esipfed.org/Documenting_Resource_Content
                "./{*}contentInfo/{*}MD_CoverageDescription/{*}dimension/{*}MD_Band/{*}sequenceIdentifier/{*}MemberName/{*}aName",
                "./{*}contentInfo/{*}MD_CoverageDescription/{*}attributeGroup/{*}MD_AttributeGroup/{*}attribute/{*}MD_SampleDimension/{*}sequenceIdentifier/{*}MemberName/{*}aName",
            ]
        },
        "access_level": {
            "path": [
                "./{*}identificationInfo//{*}resourceConstraints/{*}MD_LegalConstraints/{*}accessConstraints/{*}MD_RestrictionCode",
                "./{*}identificationInfo//{*}resourceConstraints/{*}MD_LegalConstraints/{*}accessConstraints/{*}MD_RestrictionCode@@codeListValue",
            ]
        },
        "license": {
            "path": [
                "./{*}identificationInfo//{*}resourceConstraints/{*}MD_LegalConstraints/{*}useConstraints/{*}MD_RestrictionCode[@codeListValue='license']",
                #'./{*}identificationInfo//{*}resourceConstraints/{*}MD_LegalConstraints/{*}useConstraints/{*}MD_RestrictionCode@@codeListValue',
                "./{*}identificationInfo//{*}resourceConstraints/{*}otherConstraints/{*}CharacterString",
                "./{*}identificationInfo//{*}resourceConstraints/{*}MD_LegalConstraints/{*}otherConstraints/{*}Anchor",
                "./{*}identificationInfo//{*}resourceConstraints/{*}MD_LegalConstraints/{*}otherConstraints/{*}Anchor@@xlink:href",
            ]
        },
        "related_resource": {
            "path": [
                "./{*}identificationInfo//{*}aggregationInfo/{*}MD_AggregateInformation//{*}aggregateDataSetIdentifier/*",
                "./{*}identificationInfo//{*}aggregationInfo/{*}MD_AggregateInformation//{*}aggregateDataSetName/*",
            ]
        },
        "related_resource_type": {
            "path": [
                "./{*}identificationInfo//{*}aggregationInfo/{*}MD_AggregateInformation/{*}associationType/{*}DS_AssociationTypeCode@@codeListValue",
                "./{*}identificationInfo//{*}aggregationInfo/{*}MD_AggregateInformation/{*}associationType/{*}DS_AssociationTypeCode@@codeListValue",
            ]
        },
        # resource language first (19139: identificationInfo/language, 19115-3: identificationInfo/defaultLocale),
        # then the metadata language (19139: language, 19115-3: defaultLocale)
        "language": {
            "path": [
                "./{*}identificationInfo//{*}defaultLocale/{*}PT_Locale/{*}language/{*}LanguageCode@@codeListValue",
                "./{*}identificationInfo//{*}language/{*}LanguageCode@@codeListValue",
                "./{*}language/{*}LanguageCode@@codeListValue",
                "./{*}defaultLocale/{*}PT_Locale/{*}language/{*}LanguageCode@@codeListValue",
            ],
            "first_match": True,
        },
        "coverage_spatial_coordinates": {
            "path": [
                "./{*}identificationInfo//{*}geographicElement/{*}EX_GeographicBoundingBox",
                "./{*}identificationInfo//{*}geographicElement/{*}EX_BoundingPolygon",
            ]
        },
        # ISO 19139: gmd:EX_GeographicDescription/gmd:geographicIdentifier/gmd:MD_Identifier/gmd:code
        # ISO 19115-3: gex:EX_GeographicDescription/gex:geographicIdentifier/mcc:MD_Identifier/mcc:code
        "coverage_spatial_name": {
            "path": "./{*}identificationInfo//{*}geographicElement/{*}EX_GeographicDescription"
            "/{*}geographicIdentifier/{*}MD_Identifier/{*}code"
        },
        # temporal extent (gml:TimePeriod with begin/end position, or a single gml:TimeInstant)
        "coverage_temporal_dates": {
            "path": [
                "./{*}identificationInfo//{*}temporalElement/{*}EX_TemporalExtent/{*}extent/{*}TimePeriod",
                "./{*}identificationInfo//{*}temporalElement/{*}EX_TemporalExtent/{*}extent/{*}TimeInstant",
            ]
        },
        # "./{*}identificationInfo//{*}geographicElement//{*}posList"]
    }

    # Mapping: https://www.loc.gov/ead/ag/agappb.html
    XML_MAPPING_EAD = {
        "title": {
            "path": ["./{*}archdesc/{*}did/{*}unittitle", "./{*}eadheader/{*}filedesc/{*}titlestmt/{*}titleproper"]
        },
        "publication_date": {"path": ["./{*}archdesc/{*}did/{*}unitdate"]},
        # EAD 2002: the creators are given in did/origination
        "creator": {
            "path": [
                "./{*}archdesc/{*}did/{*}origination/{*}persname",
                "./{*}archdesc/{*}did/{*}origination/{*}corpname",
                "./{*}archdesc/{*}did/{*}origination/{*}famname",
                "./{*}archdesc/{*}did/{*}corpname[@role='creator']",
                "./{*}archdesc/{*}did/{*}persname[@role='creator']",
                "./{*}archdesc/{*}did/{*}famname[@role='creator']",
            ]
        },
        "summary": {"path": "./{*}archdesc/{*}did/{*}abstract"},
        "publisher": {"path": "./{*}eadheader/{*}filedesc/{*}publicationstmt/{*}publisher"},
        "object_identifier": {
            "path": ["./{*}eadheader/{*}eadid@@url", "./{*}eadheader/{*}eadid", "./{*}eadid"],
            "first_match": True,
        },
        "keywords": {
            "path": [
                ".//{*}subject",
            ]
        },
        # language of the described material (langmaterial); langusage is the language of the finding aid
        "language": {
            "path": [
                "./{*}archdesc/{*}did/{*}langmaterial/{*}language@@langcode",
                "./{*}archdesc/{*}did/{*}langmaterial/{*}language",
                "./{*}eadheader/{*}profiledesc/{*}langusage/{*}language@@langcode",
                "./{*}eadheader/{*}profiledesc/{*}langusage/{*}language",
            ],
            "first_match": True,
        },
        "license": {"path": "./{*}archdesc//{*}userestrict"},
        "access_level": {"path": "./{*}archdesc//{*}accessrestrict"},
        "object_type": {"path": "./{*}archdesc@@level"},
        # EAD 2002 XSD uses xlink attributes, the DTD version plain href/linkrole
        "object_content_identifier_url": {
            "path": [
                "./{*}archdesc//{*}dao@@xlink:href",
                "./{*}archdesc//{*}daoloc@@xlink:href",
                "./{*}archdesc//{*}dao@@href",
                "./{*}archdesc//{*}daoloc@@href",
            ],
            "first_match": True,
        },
        "object_content_identifier_type": {
            "path": ["./{*}archdesc//{*}dao@@xlink:role", "./{*}archdesc//{*}dao@@linkrole"],
            "first_match": True,
        },
    }
    XML_MAPPING_TEI = {
        "title": {"path": ["./{*}teiHeader/{*}fileDesc/{*}titleStmt/{*}title"]},
        "creator": {"path": "./{*}teiHeader/{*}fileDesc/{*}titleStmt/{*}author"},
        "publisher": {"path": "./{*}teiHeader/{*}fileDesc/{*}publicationStmt/{*}publisher"},
        "publication_date": {"path": "./{*}teiHeader/{*}fileDesc/{*}publicationStmt/{*}date"},
        "object_identifier": {
            "path": [
                "./{*}teiHeader/{*}fileDesc/{*}publicationStmt/{*}idno[@type='DOI']",
                "./{*}teiHeader/{*}fileDesc/{*}publicationStmt/{*}idno[@type='doi']",
                "./{*}teiHeader/{*}fileDesc/{*}publicationStmt/{*}idno[@type='handle']",
                "./{*}teiHeader/{*}fileDesc/{*}publicationStmt/{*}idno[@type='URI']",
                "./{*}teiHeader/{*}fileDesc/{*}publicationStmt/{*}idno[@type='URL']",
                "./{*}teiHeader/{*}fileDesc/{*}publicationStmt/{*}idno",
            ],
            "first_match": True,
        },
        # TEI P5: keywords/term (current), keywords/list/item (deprecated form)
        "keywords": {
            "path": [
                "./{*}teiHeader/{*}profileDesc/{*}textClass/{*}keywords/{*}term",
                "./{*}teiHeader/{*}profileDesc//{*}keywords/{*}list/{*}item",
                "./{*}teiHeader/{*}encodingDesc//{*}category/{*}catDesc",
            ]
        },
        "summary": {
            "path": ["./{*}teiHeader/{*}profileDesc/{*}abstract", "./{*}teiHeader/{*}fileDesc/{*}notesStmt/{*}note"],
            "first_match": True,
        },
        "language": {
            "path": [
                "./{*}teiHeader/{*}profileDesc/{*}langUsage/{*}language@@ident",
                "./{*}teiHeader/{*}profileDesc/{*}langUsage/{*}language",
                "./{*}text@@xml:lang",
                ".@@xml:lang",
            ],
            "first_match": True,
        },
        "license": {
            "path": [
                "./{*}teiHeader/{*}fileDesc/{*}publicationStmt/{*}availability/{*}licence@@target",
                "./{*}teiHeader/{*}fileDesc/{*}publicationStmt/{*}availability/{*}licence",
            ],
            "first_match": True,
        },
        "access_level": {"path": "./{*}teiHeader/{*}fileDesc/{*}publicationStmt/{*}availability@@status"},
        "object_type": {"value": "EncodedText"},
    }
    XML_MAPPING_SPASE = {
        "title": {"path": "./*/{*}ResourceHeader/{*}ResourceName"},
        "summary": {"path": "./*/{*}ResourceHeader/{*}Description"},
        "creator": {"path": "./*/{*}ResourceHeader/{*}PublicationInfo/{*}Authors"},
        "publication_date": {
            "path": [
                "./*/{*}ResourceHeader/{*}PublicationInfo/{*}PublicationDate",
                "./*/{*}ResourceHeader/{*}ReleaseDate",
            ],
            "first_match": True,
        },
        "keywords": {"path": ".//{*}Keyword"},
        # "object_type":{"element":"./*[{*}ResourceID]"},
        "object_type": {"path": "./*/{*}ResourceType"},
        "object_identifier": {"path": "./*/{*}ResourceHeader/{*}DOI"},
        "publisher": {
            "path": ["./*/{*}ResourceHeader/{*}PublicationInfo/{*}PublishedBy", "./*/{*}NamingAuthority"],
            "first_match": True,
        },
        # SPASE >= 2.8.0: RightsList/Rights/RightsURI; SPASE 2.7.0: lowercase rightsList/rights (licence title)
        "license": {
            "path": [
                "./*/{*}AccessInformation/{*}RightsList/{*}Rights/{*}RightsURI",
                "./*/{*}AccessInformation/{*}rightsList/{*}rights",
            ]
        },
        "related_resource": {"path": "./*/{*}ResourceHeader/{*}Association/{*}AssociationID"},
        "related_resource_type": {"path": "./*/{*}ResourceHeader/{*}Association/{*}AssociationType"},
        "access_level": {"path": "./*/{*}AccessInformation/{*}AccessRights"},
        "object_content_identifier": {
            "path": "./*/{*}AccessInformation",
            "subpath": {
                "url": "{*}AccessURL/{*}URL",
                "type": "{*}Format",
                "size": "{*}DataExtent/{*}Quantity",
            },
        },
    }
