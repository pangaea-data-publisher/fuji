# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""All test records: the format records (expectations.py), the records derived from GitHub
issues (issue_records.py), the records with wrong or generic Content-Types (content_type_records.py)
and those with blank node relations (relation_records.py). The test modules import RECORDS /
FOREIGN_VALUES from here."""

from .content_type_records import CONTENT_TYPE_RECORDS, CONTENT_TYPE_STANDARDS
from .expectations import DATE, NOT_STANDARDS, SCHEMAS, SECONDARY_STANDARDS, resolve
from .expectations import FOREIGN_VALUES as _FORMAT_FOREIGN_VALUES
from .expectations import RECORDS as _FORMAT_RECORDS
from .expectations import STANDARDS as _FORMAT_STANDARDS
from .issue_records import FOREIGN_VALUES as _ISSUE_FOREIGN_VALUES
from .issue_records import ISSUE_RECORDS
from .relation_records import ANY_TARGET, RELATION_RECORDS

RECORDS: dict[str, dict] = {**_FORMAT_RECORDS, **ISSUE_RECORDS, **CONTENT_TYPE_RECORDS, **RELATION_RECORDS}
FOREIGN_VALUES = _FORMAT_FOREIGN_VALUES | _ISSUE_FOREIGN_VALUES
STANDARDS: dict[str, set] = {**_FORMAT_STANDARDS, **CONTENT_TYPE_STANDARDS}

__all__ = [
    "ANY_TARGET",
    "DATE",
    "FOREIGN_VALUES",
    "ISSUE_RECORDS",
    "NOT_STANDARDS",
    "RECORDS",
    "SCHEMAS",
    "SECONDARY_STANDARDS",
    "STANDARDS",
    "resolve",
]
