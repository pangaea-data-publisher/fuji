# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Are the test documents themselves valid against the official schemas of their standards?

Needs network access to the schema hosts, therefore skipped unless FUJI_TEST_VALIDATE_SCHEMAS=1::

    FUJI_TEST_VALIDATE_SCHEMAS=1 pytest tests/local_server/test_schemas.py -v

Set FUJI_SCHEMA_MIRROR=<mirror.json> to use local copies of the schemas instead
(see tools/validate_schemas.py).
"""

import json
import os
from pathlib import Path

import pytest

from .tools.validate_schemas import SCHEMAS, validate

pytestmark = pytest.mark.skipif(
    os.environ.get("FUJI_TEST_VALIDATE_SCHEMAS") != "1",
    reason="schema validation needs network access; set FUJI_TEST_VALIDATE_SCHEMAS=1",
)

MIRROR = (
    json.loads(Path(os.environ["FUJI_SCHEMA_MIRROR"]).read_text()) if os.environ.get("FUJI_SCHEMA_MIRROR") else None
)


@pytest.mark.parametrize("document", list(SCHEMAS))
def test_document_is_schema_valid(document):
    status, messages = validate(document, MIRROR)
    if status == "SCHEMA UNAVAILABLE":
        pytest.skip(f"{document}: schema not reachable ({messages[0][:150]})")
    if status != "VALID":
        pytest.fail(
            f"{document} is not valid against {SCHEMAS[document].url}:\n" + "\n".join(messages[:10]), pytrace=False
        )
