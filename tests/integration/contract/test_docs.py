from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker

from immune.contract_schemas import all_schema_files

pytestmark = pytest.mark.contract

ROOT = Path(__file__).parents[3]
DOCS = ROOT / "docs" / "event-contract.md"
SCHEMAS = ROOT / "contracts" / "events"


def test_event_contract_guide_examples_validate() -> None:
    text = DOCS.read_text(encoding="utf-8")
    blocks = re.findall(r"```json\n(.*?)```", text, flags=re.DOTALL)
    assert blocks, "the event-contract guide must contain JSON examples"
    for block in blocks:
        payload = json.loads(block)
        schema = json.loads(
            (SCHEMAS / f"{payload['type']}.v1.schema.json").read_text(encoding="utf-8")
        )
        Draft202012Validator(schema, format_checker=FormatChecker()).validate(payload)


def test_generated_contract_files_are_committed() -> None:
    for relative, content in all_schema_files().items():
        assert (ROOT / relative).read_text(encoding="utf-8") == content
