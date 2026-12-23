# Data files

- [`linked_vocabs/*.json`](./linked_vocabs): Vocabularies of the ontology registries, used in FsF-I2-01M. Updated by hand with `python -m fuji_server.helper.linked_vocab_harvester` (report only; `--write` changes the files).
- [`linked_vocab_harvester.yaml`](./linked_vocab_harvester.yaml): Settings of this script.
- `linked_vocab_review_<source>.tsv` ([bioregistry](./linked_vocab_review_bioregistry.tsv), [tib](./linked_vocab_review_tib.tsv), [ardc](./linked_vocab_review_ardc.tsv), [earthportal](./linked_vocab_review_earthportal.tsv)): Reviewed new namespaces of these registries (`+` is added, `-` is not). Unreviewed namespaces are only reported; `--draft` writes them to a draft of the review file. The other sources (e.g. COAR, EU, CESSDA, LOV) have no review file.
- [`access_rights.yaml`](./access_rights.yaml): Lists COAR, EPRINTS, EU, OPENAIRE access rights. Used for evaluation of the data access level, FsF-A1-01M, which looks for metadata item `access_level`.
- [`bioschemastypes.txt`](./bioschemastypes.txt)
- [`creativeworktypes.txt`](./creativeworktypes.txt)
- [`default_namespaces.txt`](./default_namespaces.txt): Excluded during evaluation of the semantic vocabulary, FsF-I2-01M.
- [`non_vocabulary_namespaces.txt`](./non_vocabulary_namespaces.txt): Namespaces of the ontology registries which are metadata schemas or databases, not vocabularies. They do not count in FsF-I2-01M-2 but stay available for other metrics (e.g. FsF-R1.2-01M, FsF-R1.3-01M).
- [`file_formats.yaml`](./file_formats.yaml): Dictionary of scientific file formats. Used in evaluation of R1.3-02D to check the file format of the data.
- [`google_cache.db`](./google_cache.db): Used for evaluating FsF-F4-01M (searchability in major catalogues like DataCite registry, Google Dataset, Mendeley, ...). Google Data search is queried for a PID in column `google_links`. It's a dataset with metadata about datasets that have a DOI or persistent identifier from `identifer.org`.
- [`identifiers_org__data.yaml`](./identifiers_org_resolver_data.yaml): Used in [`IdentifierHelper`](fuji_server/helper/identifier_helper.py).
- [`jsonldcontext.yaml`](./jsonldcontext.yaml)
- [`licenses.yaml`](./licenses.yaml): Used to populate `Preprocessor.license_names`, a list of SPDX licences. Used in evaluation of licenses, FsF-R1.1-01M.
- [`linked_vocab.yaml`](./linked_vocab.yaml)
- [`metadata_standards.yaml`](./metadata_standards.yaml): Used in evaluation of community metadata, FsF-R1.3-01M.
- [`repodois.yaml`](./repodois.yaml): DOIs from re3data (Datacite).
- [`ResourceTypes.txt`](./ResourceTypes.txt)
- [`standard_uri_protocols.yaml`](./standard_uri_protocols.yaml): Used for evaluating access through standardised protocols (FsF-A1-03D). Mapping of acronym to long name (e.g. FTP, SFTP, HTTP etc.)
