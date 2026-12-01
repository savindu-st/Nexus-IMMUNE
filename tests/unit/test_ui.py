from __future__ import annotations

import pytest

from immune.ui.placeholder import render_case, render_index

pytestmark = pytest.mark.unit


def _case() -> dict[str, object]:
    return {
        "case_id": "0192f4c1-0000-7000-8000-0000000000c1",
        "run_id": "run-2026-01-05-a",
        "case_key": "run-2026-01-05-a|01234567890123|DOCK-1|phantom_receipt",
        "status": "OPEN",
        "primary_archetype": "phantom_receipt",
        "provisional_basis": True,
        "created_at": "2026-01-05T08:00:00Z",
        "first_seen": "2026-01-05T08:15:00Z",
        "last_seen": "2026-01-05T09:15:00Z",
    }


def test_queue_marks_provisional_cases_and_links_detail() -> None:
    html = render_index([_case()], "run-2026-01-05-a")
    assert "provisional" in html
    assert "/cases/0192f4c1-0000-7000-8000-0000000000c1" in html
    assert "phantom_receipt" in html


def test_case_detail_renders_evidence_and_escapes_values() -> None:
    evidence = {
        "version": 1,
        "reason_code": "phantom_receipt",
        "state_revision": 81,
        "aggregate_version": 1,
        "state_hash": "a" * 64,
        "gtin": "01234567890123",
        "location_id": "DOCK-1",
        "lot_id": "LOT-8842",
        "qty": "12.000",
        "deadline": "2026-01-05T09:15:00Z",
        "provisional": True,
    }
    case = {**_case(), "primary_archetype": "<script>alert(1)</script>"}
    html = render_case(case, [evidence])
    assert "provisional" in html
    assert "a" * 64 in html
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
