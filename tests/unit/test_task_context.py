from __future__ import annotations

import json
from pathlib import Path

import pytest

from immune.adapters.wms.task_context import JsonTaskContext

pytestmark = [pytest.mark.unit, pytest.mark.detection]


def test_nested_task_context_mapping() -> None:
    context = JsonTaskContext.from_mapping({"run-a": {"hmac-sha256:abc": "01234567890123"}})
    assert context.expected_gtin("run-a", "hmac-sha256:abc") == "01234567890123"
    assert context.expected_gtin("run-a", "missing") is None


def test_task_context_file_list_format(tmp_path: Path) -> None:
    path = tmp_path / "tasks.json"
    path.write_text(
        json.dumps({"tasks": [{"run_id": "run-a", "task_id": "task-1", "gtin": "01234567890123"}]}),
        encoding="utf-8",
    )
    context = JsonTaskContext.from_path(path)
    assert context.expected_gtin("run-a", "task-1") == "01234567890123"


def test_task_context_rejects_invalid_gtin_and_keys() -> None:
    with pytest.raises(ValueError, match="invalid expected GTIN"):
        JsonTaskContext.from_mapping({"run-a": {"task-1": "not-a-gtin"}})
    with pytest.raises(ValueError, match="invalid task context key"):
        JsonTaskContext.from_mapping({"run-a": {"free text": "01234567890123"}})
