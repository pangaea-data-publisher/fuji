# F-UJI: recognition and parsing of metadata against local test pages

These tests do **not** check whether F-UJI behaves as before. They check two things:

1. **Recognition:** does F-UJI find the metadata in the way a page offers it?
   That covers embedded JSON-LD, meta tags, RDFa, Microdata, content negotiation, signposting
   via Link header, linkset or HTML `<link>`, and typed links.
2. **Parsing:** does F-UJI read the fields as they are written in the source document?

A separate part (`test_data_files.py`, see "Data files" below) goes one step further: it checks how
F-UJI identifies the data files behind the data links (download, s-uji, file format evaluator).

The expectations in `expectations.py` come from the test pages themselves, not from F-UJI's
previous output. **A failing test points to a problem in F-UJI.** It is not a regression alarm.

## Running

```bash
pytest tests/local_server                                   # about 20 s, no network
pytest tests/local_server/test_parsing.py -k ddi            # DDI fields only
pytest tests/local_server -k "sp-" -v                       # everything via signposting
pytest tests/local_server/test_data_files.py -v             # data files (needs s-uji)
```

The tests are synchronous and do not need `pytest-asyncio`. Each test page is harvested exactly
once per run, and all field tests read from that single result.

## Reading failures

| Message | Meaning |
|---|---|
| `NOT EXTRACTED` | The field is in the source document, but missing in F-UJI's `metadata_merged`. |
| `EMPTY VALUES` | F-UJI returned `None` or empty strings next to or instead of values. |
| `WRONG VALUE` | F-UJI returned something different from the source document. |
| `not recognised` / `misclassified as` | Offering method or format was not detected or detected wrongly. |
| `expected schema` | The metadata standard / namespace was not identified. |
| `F-UJI CRASHED` | F-UJI raised an exception while harvesting the page. |

Every failure message ends with a summary of what F-UJI found for the record: sources, offering
methods, all merged fields and the HTTP requests it made against the test server.

## Layout

```
tests/local_server/
├── expectations.py       ground truth: sources, offering method/format, field values per page
├── content_type_records.py  pages served with a wrong or generic Content-Type (ct-*, sp-linkset-*)
├── relation_records.py   typed relations to blank nodes (rel-*)
├── test_recognition.py   test_sources, test_offering, test_landing_page
├── test_parsing.py       test_field[<record>-<field>], test_no_values_from_other_nodes, ...
├── test_server.py        self-tests of the server (does it serve what the expectations assume?)
├── test_data_files.py    data files: content_identifier and file format evaluator per df-* record
├── data_files.py         generates the data files (CSV, PDF, NetCDF, ZIP, tar.gz, csv.gz, DOCX, login page)
├── server.py             test server: content negotiation, Link headers, redirects, request log
├── conftest.py           fixtures: fuji_test_server, harvested; schema.org context offline
├── contexts/             local copy of the schema.org JSON-LD context
├── tools/gen_jsonld_variants.py   generates the emb-jsonld-* pages
└── web/
    ├── _shared/          metadata documents: DataCite, oai_dc, ISO 19139, DDI, DCAT (ttl/rdf), schema.org
    ├── emb-*/            embedded: JSON-LD, DC meta tags, Highwire, OpenGraph, RDFa, Microdata
    ├── emb-jsonld-*/     24 schema.org JSON-LD variants (see below)
    ├── cn-*/             content negotiation only
    ├── sp-*/             signposting only (Link header, linkset)
    ├── html-*/           signposting or typed links as <link> in the HTML head
    ├── ct-*/             typed links to documents with a wrong or generic Content-Type
    ├── rel-*/            typed relations whose target is a blank node
    ├── env-*/            envelopes: OAI-PMH, oai_datacite, CSW, DIDL around a known record format
    ├── dl-*/             data links: DCAT accessURL/downloadURL, one file in two sources, Dataset encodingFormat
    ├── df-*/             data file tests: landing page with one data link, generated data file
    ├── pid-fuji-test/    local "PID resolver" (302 to a landing page, like doi.org)
    └── full/             everything combined (recognition only)
```

## One test page per mapping in `metadata_mapper.py`

Every metadata mapping in `fuji_server/helper/metadata_mapper.py` has at least one standard-conformant
test document (see "Schema validation of the test documents" below).

| Mapping | Standard | Record(s) | File in `web/_shared/` |
|---|---|---|---|
| `HIGHWIRE_MAPPING` | Highwire Press `citation_*` meta tags | `emb-highwire` | (embedded) |
| `EPRINTS_MAPPING` | EPrints `eprints.*` meta tags | `emb-eprints` | (embedded) |
| `DC_MAPPING` | Dublin Core meta tags | `emb-dc-meta` | (embedded) |
| `OG_MAPPING` | OpenGraph | `emb-opengraph` | (embedded) |
| `SCHEMAORG_MAPPING` / RDF collector | schema.org JSON-LD | `emb-jsonld*`, `cn-schemaorg*`, `sp-schemaorg*` | `schemaorg.jsonld`, `schemaorg-graph.jsonld` |
| `MICRODATA_MAPPING` | schema.org Microdata | `emb-microdata` | (embedded) |
| `DATACITE_JSON_MAPPING` | DataCite JSON (content negotiation): kernel-4.5 per DataCite's XML-to-JSON mapping (publisher object), JSON schema 4.3 (publisher string, `rightsUri`), JSON schema 4.2 (`rightsURI`, `schemeURI`, `affiliations`) | `cn-datacite-json`, `cn-datacite-json-43`, `cn-datacite-json-42` | `datacite.json`, `datacite-4.3.json`, `datacite-4.2.json` |
| `GENERIC_SPARQL` | Dublin Core RDF without DCAT/schema.org | `cn-dc-rdf` | `dc-rdf.ttl` |
| (RDF collector, DCAT) | DCAT 2 | `cn-dcat-*`, `sp-dcat-*`, `emb-rdfa` | `dcat.ttl`, `dcat.rdf` |
| `XML_MAPPING_DUBLIN_CORE` | OAI-PMH oai_dc | `cn-oai-dc`, `sp-oai-dc` | `oai_dc.xml` |
| `XML_MAPPING_DATACITE` | DataCite Metadata Schema 4 | `cn-datacite`, `sp-datacite` | `datacite.xml` |
| `XML_MAPPING_METS` | METS (with MODS in dmdSec) | `cn-mets` | `mets.xml` |
| `XML_MAPPING_MODS` | MODS 3.7 | `cn-mods` | `mods.xml` |
| `XML_MAPPING_EML` | EML 2.2.0 | `cn-eml` | `eml.xml` |
| `XML_MAPPING_CMD` | CLARIN CMDI 1.2 (OLAC-DcmiTerms profile) | `cn-cmdi` | `cmdi.xml` |
| `XML_MAPPING_DDI_STUDYUNIT` | DDI Lifecycle 3.2 | `cn-ddi3` | `ddi3-studyunit.xml` |
| `XML_MAPPING_DDI_CODEBOOK` | DDI Codebook 2.5 | `cn-ddi`, `sp-ddi` | `ddi-codebook.xml` |
| `XML_MAPPING_DIF` | NASA GCMD DIF 10.2 | `cn-dif` | `dif.xml` |
| `XML_MAPPING_GCMD_ISO` | ISO 19139 and ISO 19115-3 | `cn-iso19139`, `sp-iso19139`, `cn-iso19115-3` | `iso19139.xml`, `iso19115-3.xml` |
| `XML_MAPPING_EAD` | EAD 2002 | `cn-ead` | `ead.xml` |
| `XML_MAPPING_TEI` | TEI P5 header | `cn-tei` | `tei.xml` |
| `XML_MAPPING_SPASE` | SPASE 2.8.0 and 2.7.0 | `cn-spase`, `cn-spase-27` | `spase.xml`, `spase-2.7.xml` |

`test_recognition.test_schema` additionally checks that F-UJI identifies the right schema/namespace.

If F-UJI raises an exception while harvesting a page, all tests of that record fail with
`F-UJI CRASHED while harvesting: <exception> (in <file>:<line>)`; the other records are unaffected.

## Schema validation of the test documents

The test documents themselves are checked against the official schemas of their standards. This needs
network access to the schema hosts and is therefore not part of the default run:

```bash
python tests/local_server/tools/validate_schemas.py                       # report for all documents
FUJI_TEST_VALIDATE_SCHEMAS=1 pytest tests/local_server/test_schemas.py -v # as tests (unreachable schemas are skipped)
```

Validated during development against local copies of the official schemas (from the standards bodies'
repositories or provided as files):

| Document | Schema | Result |
|---|---|---|
| `datacite.xml` | DataCite kernel-4.5 (`datacite/schema`) | valid |
| `datacite.json` | No JSON schema exists for kernel-4.5; checked against the 4.3 JSON schema with `publisher.name` and `publicationYear` converted to strings, without the content-negotiation admin fields | valid |
| `datacite-4.3.json` | DataCite JSON schema 4.3 (`datacite/schema`), without the admin fields | valid |
| `datacite-4.2.json` | DataCite JSON schema 4.2, without the admin fields | valid |
| issue records (`iss*/…`) | ISO 19115-2 (gmi; namespace swapped to ISO's published gmi/1.0 for validation), DataCite 4.5, oai_dc, DDI-C 2.5, EML 2.2.0 and 2.1.1 (`NCEAS/eml` tag `RELEASE_EML_2_1_1`), DataCite JSON 4.3 | valid |
| `oai_dc.xml` | OAI-PMH `oai_dc.xsd`; DCMI `dc.xsd` used in place of `simpledc20021212.xsd` (same 15 elements) | valid |
| `iso19139.xml` | ISO 19139 `gmx.xsd` (`ISO-TC211/XML`) | valid |
| `iso19115-3.xml` | ISO 19115-3 `mds/2.0/mds.xsd` (`ISO-TC211/XML`) | valid |
| `ddi-codebook.xml` | DDI-Codebook 2.5 `codebook.xsd` | valid |
| `ddi3-studyunit.xml` | DDI-Lifecycle 3.2 (`ddialliance/ddi-l_3`, tag `DDI_3.2`) | valid |
| `mods.xml` | MODS 3.7 `mods-3-7.xsd` | valid (1) |
| `mets.xml` | METS 1.12.1 (`mets/METS-schema`); the embedded MODS record separately against MODS 3.7 | valid (1) |
| `eml.xml` | EML 2.2.0 (`NCEAS/eml`) | valid |
| `cmdi.xml` | CMDI 1.2 envelope (`clarin-eric/cmdi-toolkit`) + profile `clarin.eu:cr1:p_1288172614026` (OLAC-DcmiTerms) | valid |
| `dif.xml` | DIF 10.2 `dif_v10.2.xsd` + `UmmCommon_1.2.xsd` (`nasa/Common-Metadata-Repository`) | valid |
| `ead.xml` | EAD 2002 (`SAA-SDT/EAD2002`) | valid (1) |
| `spase.xml` | SPASE 2.8.0, XSD 1.1 | valid |
| `spase-2.7.xml` | SPASE 2.7.0 (`spase-group/spase-base-model`), XSD 1.1 | valid |
| `tei.xml` | TEI P5 4.12.0 `tei_all.rng` (TEI release) | valid |

(1) MODS, METS and EAD 2002 import the Library of Congress variant of XLink, which was not reachable;
the official W3C XLink schema with the LoC attribute-group names as aliases was used instead. The
element structure is fully validated, the xlink attribute types are approximated.

Wrapper schemas such as METS accept embedded records with `processContents="lax"` and would not
report their errors, so `validate_schemas.py` validates embedded records (`Schema.embedded`) separately.

The other test pages were checked for syntax: all Turtle, RDF/XML and JSON-LD files parse with rdflib,
all JSON-LD blocks in HTML pages parse (except `emb-jsonld-cdata`, which is deliberately non-conformant),
the HTML pages parse without HTML5 errors, and RDFa, Microdata and OpenGraph extract as expected with extruct.

`tools/validate_schemas.py --mirror mirror.json` uses local copies of the schemas instead of downloading them.

## schema.org JSON-LD variants

All variants describe the same dataset and differ only in syntax:

| Record | Variant |
|---|---|
| `emb-jsonld` | nested |
| `emb-jsonld-graph` | `@graph` with flat nodes, references via `@id` |
| `emb-jsonld-graph-webpage` | `@graph` like WordPress/Yoast: WebPage.mainEntity → Dataset, breadcrumbs |
| `emb-jsonld-mainentity` / `-about` | Dataset under WebPage.mainEntity or ItemPage.about |
| `emb-jsonld-array` / `-array-noise-first` | top-level array, Dataset first or not first |
| `emb-jsonld-multi-script` / `-noise-first` | several `<script>` blocks |
| `emb-jsonld-http-context` / `-context-object` / `-context-array` | `@context` as http URL, as object with `@vocab`, as list |
| `emb-jsonld-prefixed` | `schema:` prefixes |
| `emb-jsonld-expanded` | expanded JSON-LD without `@context` |
| `emb-jsonld-type-array` | `"@type": ["Dataset", "CreativeWork"]` |
| `emb-jsonld-catalog` / `-included-in-catalog` / `-reverse` | Dataset in a DataCatalog, with includedInDataCatalog, via `@reverse` |
| `emb-jsonld-haspart` / `-two-datasets-related-first` | several datasets on one page |
| `emb-jsonld-pid-id` / `-no-id` | `@id` is a PID or a blank node |
| `emb-jsonld-identifier-propertyvalue` | identifier as PropertyValue |
| `emb-jsonld-cdata` | JSON inside `//<![CDATA[ … //]]>`. Deliberately non-conformant (not valid JSON in `text/html`, CDATA is an XHTML habit); robustness case for real-world CMS pages |
| `emb-jsonld-creator-list` | creator as `@list` |

The graph form is also available via content negotiation (`cn-schemaorg-graph`) and signposting
(`sp-schemaorg-graph`). `test_no_values_from_other_nodes` checks that F-UJI does not take over
titles or licences of catalogues, sub-datasets or neighbouring nodes.

## Records derived from GitHub issues

`issue_records.py` adds records that reproduce how metadata was presented in F-UJI issues
(https://github.com/pangaea-data-publisher/fuji/issues): the same format, serialisation, property,
link type or Content-Type as in the issue. Each record checks only the metadata the issue is about
(plus the title where it shows that the document was read at all). Record directories are named
`iss<number>-<topic>`; `_record.json` describes the presentation. Records for open issues are
marked "(open)"; their tests fail until the issue is resolved. `records.py` combines these
records with the format records of `expectations.py`.

Additional comparison rules used by these records (see `test_parsing.py`):
`related_resources` (target + relation type), `object_content_details` (type and size of a data
link), `object_format`, `object_size`, `measured_variable`, `coverage_spatial` (bounding box in the order
west, south, east, north and place name, in one entry), `coverage_temporal` (start and end date in
one entry). `test_namespaces` checks that namespaces
used in the metadata (PROV, Croissant) are recorded. A tuple as expected value lists alternatives.

Status against F-UJI (local development version with the mapping fixes, December 2026):

| Record | Issue | Presentation | Checked | Status |
|---|---|---|---|---|
| `iss610-typedlink-iso-charset` | #610 | ISO 19139 linked via <link rel=describedby>, served as 'application/vnd.iso19139.metadata+xml; charset=utf-8' | `title`, `summary`, `creator`, `publisher`, `publication_date`, `keywords`, `object_identifier`, `license`, `language`, `object_type`, `object_content_identifier` | pass |
| `iss610-cn-xml-charset` | #610 | DataCite XML via content negotiation, Content-Type with '; charset=utf-8' | `title`, `summary`, `creator`, `publisher`, `publication_date`, `keywords`, `object_identifier`, `license`, `language`, `object_type`, `access_level` | pass |
| `iss610-cn-jsonld-charset` | #610 | schema.org JSON-LD via content negotiation, Content-Type with '; charset=utf-8' | `title`, `summary`, `creator`, `publisher`, `publication_date`, `keywords`, `object_identifier`, `license`, `language`, `object_type`, `object_content_identifier`, `access_free` | pass |
| `iss610-cn-turtle-charset` | #610 | DCAT Turtle via content negotiation, Content-Type with '; charset=utf-8' | `title`, `summary`, `creator`, `publisher`, `publication_date`, `keywords`, `object_identifier`, `license`, `language`, `object_type`, `object_content_identifier`, `access_level` | pass |
| `iss544-describedby-octet-stream` | #544 | <link rel=describedby type=application/ld+json href=metadata.jsonld>; the server (like GitLab Pages for unknown extensions) sends application/octet-stream | `title`, `summary`, `creator`, `publisher`, `publication_date`, `keywords`, `object_identifier`, `license`, `language`, `object_type`, `object_content_identifier`, `access_free` | pass |
| `iss402-describedby-query` | #402 | <link rel=describedby href='getSchemaOrg.php?id=ZA3950'> (relative URL with query string) | `title`, `summary`, `creator`, `publisher`, `publication_date`, `keywords`, `object_identifier`, `license`, `language`, `object_type`, `object_content_identifier`, `access_free` | pass |
| `iss113-linkheader-alternate-query` | #113 | HTTP Link header rel=alternate type=application/ld+json to '<landing>?format=JSONLD' | `title`, `summary`, `creator`, `publisher`, `publication_date`, `keywords`, `object_identifier`, `license`, `language`, `object_type`, `object_content_identifier`, `access_free` | pass |
| `iss507-embedded-and-describedby` | #507 | the same schema.org JSON-LD embedded in <script> AND linked via <link rel=describedby> | `title`, `summary`, `creator`, `publisher`, `publication_date`, `keywords`, `object_identifier`, `license`, `object_type`, `object_content_identifier` | pass |
| `iss329-rocrate-as-json` | #329, #325, #542 | the PID resolves directly to an RO-Crate metadata file served as application/json (no HTML landing page); the root Dataset './' must win over the descriptor | `title`, `summary`, `creator`, `publisher`, `publication_date`, `keywords`, `object_identifier`, `license`, `object_content_identifier`, `object_content_details` | pass |
| `iss542-rocrate-describedby` | #542, #325 | RO-Crate metadata file linked via <link rel=describedby type=application/ld+json> | `title`, `summary`, `creator`, `publisher`, `publication_date`, `keywords`, `object_identifier`, `license`, `object_content_identifier`, `object_content_details` | pass |
| `iss542-rocrate-text-plain` | #542 | RO-Crate file served as text/plain (as raw.githubusercontent.com does) | `title`, `summary`, `creator`, `publisher`, `publication_date`, `keywords`, `object_identifier`, `license`, `object_content_identifier`, `object_content_details` | pass |
| `iss595-mimetype-urls` | #595 | '@context': {'@vocab': ...}, encodingFormat as mime-type.com URLs, data access via potentialAction/target EntryPoint (contentType + ftps URL), as in the ESIP science-on-schema.org guide | `title`, `object_format`, `object_content_identifier`, `object_content_details` | pass |
| `iss556-related-isbasedon-citation` | #556, #443 | related resources as schema.org isBasedOn (CreativeWork object with url) and citation | `title`, `related_resources` | pass |
| `iss308-headline` | #308 | schema.org Article whose title is given as headline (no name) | `title`, `object_type` | pass |
| `iss279-sameas-handle` | #279, #294 | an additional identifier of the dataset given as sameAs (Handle) | `title`, `object_identifier` | pass |
| `iss449-datadownload-url` | #449 | distribution/DataDownload gives the data link as 'url' (no contentUrl) | `title`, `object_content_identifier` | pass |
| `iss322-contentsize-units-iana-type` | #322, #225 | contentSize '458746 B' (number with unit), encodingFormat as IANA media type URL | `title`, `object_content_details` | pass |
| `iss248-creator-name-variants` | #248 | one creator with name only, one with givenName/familyName only - no 'None None' creators | `title`, `creator` | pass |
| `iss304-context-redeclared-in-graph` | #304 | top-level @context and the Dataset node in @graph declares @context again | `title`, `summary`, `creator`, `publisher`, `publication_date`, `keywords`, `object_identifier`, `license`, `object_type` | pass |
| `iss313-organization-only` | #313, #256 | the page has JSON-LD of type Organization only - its name must not become a dataset title | nothing (no dataset metadata) | pass |
| `iss452-prov-in-jsonld` | #452, #602 | PROV-O properties (prefix prov) in schema.org JSON-LD | `title`, namespaces | pass |
| `iss561-croissant` | #561 | Croissant 1.0 metadata (schema.org Dataset + cr: FileObject/RecordSet) | `title`, `summary`, `creator`, `publisher`, `publication_date`, `keywords`, `object_identifier`, `license`, `object_type`, `object_content_identifier`, namespaces | pass |
| `iss331-csvw-columns` | #331 | measured variables as CSVW tableSchema/columns/name, as in Google's dataset documentation | `title`, `measured_variable` | pass |
| `iss249-plain-meta-title` | #249 | <meta name='title'> and <meta name='description'> without DC. prefix (obvious DC elements) | `title`, `summary` | pass |
| `iss264-dc-case-insensitive` | #264 | DC meta tag names in mixed case (dc.Title, DC.CREATOR, dc.Description, DC.Date) | `title`, `summary`, `creator`, `publication_date` | pass |
| `iss164-dc-multiple-identifiers` | #164, #166 | two DC.identifier tags (landing page URL and a PID URL) - both must be kept | `title`, `object_identifier` | pass |
| `iss169-dcterms-relations` | #169 | sub-properties of dcterms:relation as DCTERMS meta tags | `title`, `related_resources` | pass |
| `iss175-dc-rights-license` | #175 | the licence is only given as URL in DC.rights (no DCTERMS.license) | `title`, `license` | pass |
| `iss486-oai-dc-openaire-rights` | #486 | oai_dc following the OpenAIRE guidelines - access right (info:eu-repo/semantics/...) and licence URL, both as dc:rights | `title`, `access_level`, `license` | pass |
| `iss186-dcat-distribution-bytesize` | #186 | size and type of the data in dcat:Distribution (dcat:byteSize, dcat:mediaType) | `title`, `object_content_details` | pass |
| `iss183-dcat-accessrights-statement` | #183 | dcterms:accessRights pointing to a dcterms:RightsStatement with a description | `title`, `access_level` | pass |
| `iss187-rdflicense` | #187 | dcterms:license from the purl.org/NET/rdflicense vocabulary | `title`, `license` | pass |
| `iss451-odrl-haspolicy` | #451 | rights given as odrl:hasPolicy (ODRL policy) instead of dcterms:accessRights | `title`, `access_level` | pass |
| `iss283-dcat-plus-other-resources` | #283 | DCAT plus another titled resource (the web page) - the generic SPARQL results must not overwrite the DCAT values | `title`, `summary`, `creator`, `publisher`, `publication_date`, `keywords`, `object_identifier`, `license`, `language`, `object_type`, `object_content_identifier`, `access_level` | pass |
| `iss284-dcat-as-jsonld` | #284 | DCAT (not schema.org) serialised as JSON-LD, via content negotiation | `title`, `summary`, `creator`, `publisher`, `publication_date`, `keywords`, `object_identifier`, `license`, `language`, `object_type`, `object_content_identifier`, `access_level` | pass |
| `iss226-skos-conceptscheme` | #226 | a SKOS ConceptScheme (vocabulary) described with DCTERMS | `title`, `summary`, `creator`, `publisher`, `publication_date`, `license` | pass |
| `iss95-owl-ontology` | #95 | an OWL ontology described with DCTERMS and VANN (as in VOAF) | `title`, `summary`, `creator`, `publisher`, `publication_date`, `license` | pass |
| `iss210-iso19115-2` | #210 | ISO 19115-2 (gmi:MI_Metadata) via content negotiation | `title`, `summary`, `creator`, `publisher`, `publication_date`, `keywords`, `object_identifier`, `license`, `language`, `object_type`, `object_content_identifier` | pass |
| `iss604-datacite-xml-sizes-formats` | #604, #550, #310 | DataCite XML with sizes ('2048 bytes') and formats ('text/csv') | `title`, `object_format`, `object_size` | pass |
| `iss550-datacite-json-sizes-formats` | #550, #604, #310 | DataCite JSON with sizes and formats | `title`, `object_format`, `object_size` | pass |
| `iss543-eml-2-1-1` | #543 (open) | EML 2.1.1 (as used by OBIS/GBIF) with the data link in distribution/online/url | `title`, `summary`, `creator`, `publisher`, `publication_date`, `keywords`, `object_identifier`, `license`, `language`, `object_content_identifier` | pass |
| `iss543-eml-citations` | #543 (open) | EML 2.2.0 with related publications as usageCitation and literatureCited | `title`, `related_resources` | pass |
| `iss538-schemaorg-coverage` | #538, #537 | schema.org spatialCoverage (Place with name and GeoShape box) and temporalCoverage (ISO 8601 interval) | `title`, `coverage_spatial`, `coverage_temporal` | pass |
| `iss538-datacite-coverage` | #538 | DataCite geoLocations (place + box) and date dateType=Collected (interval) | `title`, `coverage_spatial`, `coverage_temporal` | pass |
| `iss538-iso19139-coverage` | #538 | ISO 19139 gmd:extent with geographic description, bounding box and gml:TimePeriod | `title`, `coverage_spatial`, `coverage_temporal` | pass |
| `iss538-eml-coverage` | #538 | EML coverage (geographicCoverage with description and boundingCoordinates, temporalCoverage rangeOfDates) | `title`, `coverage_spatial`, `coverage_temporal` | pass |
| `iss538-ddi-coverage` | #538 | DDI Codebook sumDscr with timePrd, geogCover and geoBndBox | `title`, `coverage_spatial`, `coverage_temporal` | pass |
| `iss537-dcat-coverage` | #537 | DCAT dcterms:spatial (dcterms:Location with locn:geographicName and dcat:bbox as WKT) and dcterms:temporal (PeriodOfTime with dcat:startDate/endDate) | `title`, `coverage_spatial`, `coverage_temporal` | pass |
| `iss537-dc-meta-coverage` | #537 | DCTERMS.spatial as DCMI Box and DCTERMS.temporal as DCMI Period (DCSV encoding) | `title`, `coverage_spatial`, `coverage_temporal` | pass |

All records pass. F-UJI changes these records depend on (December 2026):

* `iss175`, `iss486`: licence URLs in rights fields (`dc:rights`, DataCite `rightsList`, ...) are moved to
  `license` centrally when the metadata is merged; access rights (`info:eu-repo/semantics/...Access`,
  COAR, EU access-right table) stay in `access_level`.
* `iss313`: schema.org core metadata is only taken from a CreativeWork (or subtype) main entity, never
  from an Organization or Person.
* `iss595`, `iss322`: `encodingFormat` / `fileFormat` of the dataset become `object_format`. Only IANA
  media type URLs are normalised to the plain MIME type; other URLs (mime-type.com) are kept as given.
* `iss537`, `iss538`: coverage is harmonised for all formats by `CoverageHelper`:
  `coverage_spatial` = `{"name", "coordinates"}` with floats in GeoJSON order (`[west, south, east,
  north]`, a point as `[lon, lat]`), `coverage_temporal` = `{"start", "end", "name"}`. DCAT
  (`locn:geographicName`, WKT in `dcat:bbox`/`locn:geometry`, `dcterms:temporal` periods), DCSV and
  ISO 8601 intervals are parsed.
* `iss331`: CSVW column names (`csvw:tableSchema`/`csvw:column(s)`/`csvw:name`) are measured variables.
* DataCite XML related identifiers carry their relation in `relation_type` (was `resource_type`).
* `env-oai-datacite`, `env-oai-pmh-oai-datacite`: the `oai_datacite` envelope is unpacked (also inside OAI-PMH).
* `cn-mets`: the data links of the METS envelope (`fileSec`, with `MIMETYPE`) complete those of the
  wrapped MODS record instead of being dropped.

## Croissant

`emb-croissant`: Croissant 1.0 (schema.org extension for ML datasets by MLCommons, used by Hugging Face,
Kaggle and OpenML), embedded JSON-LD with the official 1.0 context. Besides the schema.org core:

* `cr:FileObject` in `distribution` (`contentUrl`, `encodingFormat`, `contentSize`) are data links.
* A `cr:FileSet` (files inside an archive, selected by a glob in `includes`) has no URL and is no data link;
  its `encodingFormat` is a format of the dataset (`object_format`).
* The `name` of the fields (`cr:recordSet/cr:field`, also `cr:subField`) are the measured variables.

## CSL-JSON

doi.org answers `Accept: application/vnd.citationstyles.csl+json` for the DOIs of all major registration
agencies (DataCite, Crossref, mEDRA, JaLC, KISTI), so CSL-JSON is a common fallback where no DataCite JSON
exists. F-UJI requests it like DataCite JSON (PID URL if `use_datacite`, otherwise the landing page).

| Record | Content |
|---|---|
| `cn-csl-datacite` | DataCite flavour: `categories`, `copyright` (rights statement as text), `URL` = landing page |
| `cn-csl-crossref` | Crossref flavour: `subject`, `license` list, JATS `abstract`, `link` list (the data link with its type; the similarity-checking copy is not a data link), `resource.primary.URL` |

## Metadata standards

`test_recognition.test_standards` checks that F-UJI identifies the metadata standard the way its community
standards metric (FsF-R1.3-01M) does: from the namespaces of the harvested metadata, looked up in
`fuji_server/data/metadata_standards.yaml` (no repository APIs). Expected names per record are in
`expectations.STANDARDS`; `NOT_STANDARDS` lists false positives that must not appear.

The lookup (`NamespaceMatcher`, no fuzzy matching): every URI of a standard (`urls`) matches exactly;
identifiers of type `namespace` and `schema` also match as prefix at a segment boundary (`/`, or `:` for
URNs like `ddi:instance:3_2`), the longest prefix wins, a bare host is never a prefix. http/https and a
leading `www.` are ignored. `tests/helper/test_metadata_standards_yaml.py` checks the YAML for duplicate
fuji ids and for namespaces or schemas registered for more than one standard.

The URIs looked up are the evidence of each harvested document (`metadata_unmerged[...]["standard_evidence"]`):

| level | what | examples |
|---|---|---|
| `declared` | stated explicitly | `conformsTo` of the main entity or of a node `about` it (RO-Crate descriptor), `profile` parameter of the Content-Type, `profile` attribute of a typed link, `Link: rel="profile"` |
| `root` | determines the document | XML root element (and METS as envelope), the format detected from it, its schema location; JSON-LD context URLs and `@vocab`; namespace of the main entity's `rdf:type` |
| `secondary` | used within the document | other XML namespaces (GML in ISO 19139), RDF predicates (Dublin Core terms in DCAT), JSON-LD prefixes (PROV) |

Namespaces of values (licenses, ORCIDs, record URLs) are no evidence. Secondary evidence only counts with
`metadata_standards_secondary_evidence = true` in `server.ini` (default false): `NOT_STANDARDS` lists the
standards found only that way, `test_standards_with_secondary_evidence` checks `SECONDARY_STANDARDS` with the
switch on. `std-profile-content-type`, `std-profile-link` and `std-rel-profile` are plain schema.org documents
whose standard (RO-Crate, Croissant) is only declared.

Envelopes (OAI-PMH, CSW, DIDL) must not be reported as the standard of the record they carry.

RO-Crate is identified by its JSON-LD `@context` (`https://w3id.org/ro/crate/1.1/context`), which the RDF
collector adds to the namespaces. `sp-rocrate` offers the RO-Crate file via signposting (`describedby` with
`profile="https://w3id.org/ro/crate"`); the `iss*-rocrate-*` records cover the other ways.

## Signposting on landing pages which are no HTML pages

Signposting is defined on the HTTP level, so the Link header is read for every landing page, also for non HTML
ones. `sp-nonhtml-landing` serves a PDF as landing page with the same Link header as `sp-datacite`
(`describedby` → DataCite XML, `item`, `license`, `cite-as`); the expectations are the same.

## Values of the links themselves

`cite-as`, `item` and `license` links carry metadata themselves (object identifier, data links, licence). F-UJI
merges them like any other source: `SIGNPOSTING_LINKS` for the Link header / linkset, `TYPED_LINKS` for `<link>`
elements in the HTML head, offering method/format `(signposting, links)` resp. `(typed_links, links)`. Data links of
several sources are merged by URL (a known link is completed with the details it lacks).

## Landing page state

F-UJI classifies the response to the landing page URL (`LandingPageState`, checked by `test_landing_page_state`):

| record          | status | state           | used                                                   |
|-----------------|--------|-----------------|--------------------------------------------------------|
| (all others)    | 200    | `accessible`    | yes                                                    |
| `lp-tombstone`  | 410    | `tombstone`     | read (embedded metadata, Link header), not accessible  |
| `lp-forbidden`  | 403    | `auth_required` | no - not even its Link header                          |
| `lp-accepted`   | 202    | `not_delivered` | no (mostly an anti-bot challenge)                      |

The server option `landing_status` sets the status of every response to the landing page URL.

## Requests per URL and Accept header

Each record is harvested inside `FAIRCheck.request_context()`, like in the API controller, so the content
cache and the request memo of `RequestHelper` are active. The memo key (URL, Accept, credentials) is known
before sending: an identical request takes over the response of the first one, and a request whose redirect
reaches an URL already requested with the same Accept header stops there (e.g. content negotiation on the
PID `pid-fuji-test`, which redirects to the landing page `emb-jsonld-pid-id`). `test_no_repeated_requests`
checks for every record that no URL is requested twice with the same Accept header and User-Agent (the retry
with a browser-like User-Agent after a 403 is a different request). `HarvestResult.all_requests` holds all
requests to the test server during a harvest, also those to other records.

## Envelopes

Repositories often deliver a known record format inside a protocol or packaging format. F-UJI has to
unpack it first. The `env-*` records (content negotiation, `application/xml`) wrap the shared documents
and expect the same fields as the plain record:

| Record | Envelope | Record inside |
|---|---|---|
| `env-oai-pmh-oai-dc` | OAI-PMH `GetRecord` | oai_dc |
| `env-oai-pmh-datacite` | OAI-PMH `GetRecord` (`metadataPrefix=datacite`) | DataCite |
| `env-oai-datacite` | `oai_datacite` (DataCite's OAI-PMH format) | DataCite |
| `env-oai-pmh-oai-datacite` | OAI-PMH around `oai_datacite`: two envelopes | DataCite |
| `env-csw-iso19139` | OGC CSW `GetRecordByIdResponse` | ISO 19139 |
| `env-didl-mods` | MPEG-21 DIDL | MODS |

METS is covered by `cn-mets`. The schema tests validate the envelope and, separately, the record inside
(the envelope schemas accept any content).

## Data links in the metadata

What the metadata says about the data files is checked like every other field:

* `object_content_identifier`: the set of data link URLs (exact: a landing page or a blank node must not
  appear as a data link).
* `object_content_details`: type and size per data link, where the document gives them. The shared
  documents carry them: schema.org `encodingFormat`/`contentSize`, DCAT `mediaType`/`byteSize`,
  DDI `fileType`, CMDI `@mimetype`, METS `@MIMETYPE`, EAD `dao/@xlink:role`, SPASE `Format`,
  Microdata, RDFa and the signposting `item` type. `data.csv` is 138 bytes.
* `object_format` / `object_size`: formats and size of the dataset as a whole (DataCite `formats`/`sizes`,
  `encodingFormat` of a schema.org Dataset).

Further records (`dl-*`):

| Record | Checks |
|---|---|
| `dl-dcat-access-download` | DCAT-AP distribution with `accessURL` (= landing page) and `downloadURL`: only the file is a data link |
| `dl-two-sources` | type from the embedded JSON-LD, size from the DCAT document: one merged data link with both |
| `dl-dataset-encodingformat` | `encodingFormat` of the Dataset (MIME type and IANA URL) becomes `object_format` |

`dl-dcat-access-download` fails at present: F-UJI takes `accessURL` before `downloadURL`
(`metadata_collector_rdf.py`, DCAT distributions), so the landing page becomes the data link and the file is lost.

## Data files

`test_data_files.py` checks what happens after the metadata: F-UJI downloads the files behind the data
links (`harvest_all_data`, at most 1 MB per file), identifies them with s-uji, also the files inside
archives (s-uji's `contains`), and the file format evaluator (FsF-R1.3-02D) counts their formats.
This is F-UJI's (and s-uji's) behaviour, not metadata recognition, so it has its own module.

The test server generates the data files (`data_files.py`, deterministic, no binary files in the
repository) for records with `"generated_files"` in `_record.json`. Each `df-*` record has a landing page
with embedded JSON-LD and one data link:

| Record | Data file | Expected |
|---|---|---|
| `df-csv`, `df-pdf`, `df-netcdf` | single files | identified type = format counted |
| `df-zip` | ZIP with CSV + PDF | ZIP, CSV and PDF identified, the members listed; CSV and PDF counted, not ZIP |
| `df-zip-large` | ZIP of 3 MB (CSV + PDF first), server without range requests | the same, although the download is cut off at 1 MB (no central directory) |
| `df-zip-large-tail` | ZIP of 3 MB with a JSON file at the end | the end is read with a range request: all four files listed, the one in between by name only |
| `df-zip-no-extension` | ZIP at `download`, no type in the metadata, `application/octet-stream` | recognised as ZIP by its content |
| `df-tar-gz`, `df-csv-gz` | gzip compressed TAR / CSV | the enclosed formats counted, not gzip |
| `df-docx` | Word document (a ZIP) | DOCX counted, not the XML parts inside |
| `df-login-page` | HTML login page instead of the promised CSV | CSV counted (the type in the metadata is trusted), but not verified by FsF-R1-01M |
| `df-not-found` | 404 | only the type from the metadata is known |
| `df-redirect` | 302 to the file | followed |
| `df-header-only` | no type in the metadata, `sst.nc` served as `application/x-netcdf`, unknown content | nothing counted: neither the Content-Type nor the file name |

Three tests per record:

* `test_data_file`: the entry in `fuji.content_identifier`: status, the content type on three levels
  (`claimed_content_type` from the metadata, `declared_content_type` = the Content-Type the server sent,
  `detected_content_types` = identified by s-uji from the content only), `archive_members`, `truncated`.
  The former `tika_content_type` must not appear any more.
* `test_file_formats`: `setFileFormatDict()` of the file format evaluator. It counts the type given in the
  metadata (also if the content does not verify it, e.g. a login page in between) and the types identified
  in the content, not the Content-Type of the response and not the file name.
* `test_claimed_type_check`: how FsF-R1-01M compares the type given in the metadata with the content
  (`check_claimed_type`: `detected`, `consistent` - e.g. CSV identified as plain text -, `not_identifiable`,
  `contradicts`). The Content-Type of the response does not verify the claimed type.

Expected types allow alternatives: s-uji identifies a CSV file from its content as `text/plain`.

The tests need s-uji; with only a stub installed they are skipped. The archive records need s-uji after
1.0.4 (Tika's container types in `CONTAINER_PUIDS`, no member list for formats built on a container such
as DOCX); `df-zip-large-tail` also needs the listing of entries that lie between head and tail
(`container.py`, `zip_children`).

## Wrong or generic Content-Types

F-UJI records three content types per document (`fuji_server/helper/mime_helper.py`): the type a typed
link claims, the Content-Type the server declares, and the types s-uji detects in the content. The
collectors parse a document as the detected type if the declared one is generic (`application/xml`,
`application/json`, `text/plain`, `application/octet-stream` ...) or contradicts the content
(`MetaDataCollector.parsing_content_type`). The records are in `content_type_records.py`:

| Record | Presentation | Expected |
|---|---|---|
| `ct-describedby-rdfxml-as-xml` | `<link rel=describedby type=application/xml>` to DCAT RDF/XML, served as `application/xml` | handed from the XML to the RDF collector with the retrieved response: DCAT fields, source `RDF_SIGNPOSTING_LINKS`, no second request |
| `ct-describedby-xml-as-text` | DataCite XML served as `text/plain` | parsed as XML: DataCite fields |
| `ct-describedby-jsonld-is-turtle` | link type `application/ld+json`, document is Turtle served as `text/turtle` | the response decides, not the type of the link: DCAT fields |
| `ct-describedby-html-as-rdfxml` | HTML error page served as `application/rdf+xml` | skipped, no metadata |
| `sp-linkset-text-plain`, `sp-linkset-octet-stream` | the JSON linkset of `sp-linkset` served as `text/plain` / `application/octet-stream` | recognised as JSON by its content: the same as `sp-linkset` |

`test_server.test_wrong_content_types_are_served` checks that the server really sends these Content-Types.
The detection needs s-uji with the content signatures of `signatures/custom/basic.xml` (JSON, JSON-LD,
Linkset, Turtle, N-Triples ...); without them `sp-linkset-*` cannot be recognised by content.

## Typed relations to blank nodes

For FsF-I3-01M it only matters that a typed relation exists and something is linked with it. A schema.org
object without `@id` is a blank node; its `url`, `identifier` or `sameAs` is reported if given, otherwise the
blank node itself (as F-UJI 4.0.1 did). Blank node ids change in every run, so `related_resources` accepts
`ANY_TARGET` (`"*"`) as target: some related resource with that relation type (`relation_records.py`):

| Record | Relation |
|---|---|
| `rel-catalog-name-only` | `includedInDataCatalog` to a DataCatalog with a name only (as data.icos-cp.eu) |
| `rel-ispartof-propertyvalue` | `isPartOf` a Dataset whose identifier is a PropertyValue |
| `emb-jsonld-included-in-catalog` | `includedInDataCatalog` to a DataCatalog with url: the url is the target |

## How values are compared

`test_parsing.check_field` ignores pure representation differences:

- `"Doe, Jane"` equals `"Jane Doe"`.
- `eng` and `…/iso639-1/en` equal `en`.
- `2024/01/03` and `2024-01-03T00:00:00` equal `2024-01-03`, and `2024` is enough for DataCite (it only has `publicationYear`).
- `https://schema.org/Dataset` equals `Dataset`.

Content is compared strictly. Missing, wrong, additional or empty (`None`) values fail.

A field is only expected if the source document provides it unambiguously. Examples of fields that
are deliberately not expected: `dc:rights` in oai_dc (licence or access right), a licence in DDI 2.5
(no licence element; `useStmt/conditions` are general conditions of use), an identifier on the
Highwire page (no `citation_doi`/`citation_id`; `citation_public_url` is a page URL).
The comments in `expectations.py` explain each decision.

## Adding a test page

1. Create `web/<name>/` with an `index.html` and/or a `_record.json` (see the docstring in `server.py`).
2. Add the expected sources, offering method and fields to `expectations.RECORDS`. Fields that are
   already described in a `DOC_*` can be combined with `merge(...)`.
3. `{{LANDING}}` and `{{BASE}}` are replaced in the served files. In the expectations they are called
   `LANDING` and `BASE`.
4. For a record reproducing a GitHub issue, add it to `issue_records.ISSUE_RECORDS` with `"issues": [...]`
   and name the directory `iss<number>-<topic>`.

Server options in `_record.json` besides `conneg`, `link_header`, `mime_types`, `landing_page`, `landing_status`,
`redirect`: `content_type_suffix` (appended to every non-HTML Content-Type, e.g. `"; charset=utf-8"`)
`query_files` (serve a file for the landing URL with a given query string, e.g.
`{"format=JSONLD": "schemaorg.jsonld"}`), `generated_files` (a data file generated by `data_files.py`,
e.g. `{"data.zip": "zip_small"}`; answers range requests `bytes=-N` with 206), `no_range` (no range
requests for the generated files) and `file_redirects` (302 from one file to another).

## Offline

A schema.org JSON-LD context (`"@context": "https://schema.org/"`) would otherwise be fetched from the
web. Without network access F-UJI would then silently drop the JSON-LD. The tests therefore use
`contexts/schemaorg-context.jsonld`, and for RO-Crate the official RO-Crate 1.1 context
(`contexts/rocrate-1.1-context.jsonld`, from `ResearchObject/ro-crate`). Set `FUJI_TEST_LIVE_CONTEXTS=1`
to let F-UJI load the real contexts.

DataCite API and GitHub lookups are switched off (`use_datacite=False`, `use_github=False`).
