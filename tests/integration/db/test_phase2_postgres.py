from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

import psycopg
import pytest

from immune.adapters.demo_phase2 import run_in_memory, run_postgres
from immune.adapters.simulator.phase2 import Phase2ScenarioSpec

pytestmark = pytest.mark.db


def _spec() -> Phase2ScenarioSpec:
    base = Phase2ScenarioSpec.from_path()
    return replace(
        base,
        run_id=f"run-phase2-{uuid4().hex[:16]}",
        horizon_hours=8,
    )


def test_postgres_and_in_memory_phase2_hashes_agree(db_url: str) -> None:
    spec = _spec()
    memory = run_in_memory(spec)
    disk = run_postgres(spec, db_url)
    assert disk.summary.state_hash == memory.summary.state_hash
    assert disk.summary.action_log_hash == memory.summary.action_log_hash
    assert disk.summary.state_hash_version == "twin.v2"


def test_postgres_normalized_twin_and_corrections_round_trip(
    db_url: str, db: psycopg.Connection[tuple[object, ...]]
) -> None:
    spec = _spec()
    run = run_postgres(spec, db_url)
    assert run.summary.state_hash_version == "twin.v2"
    assert run.summary.corrections >= 2
    balances = db.execute(
        "SELECT count(*) FROM twin.stock_balance WHERE run_id=%s AND on_hand > 0",
        (spec.run_id,),
    ).fetchone()
    assert balances is not None and balances[0] >= 2
    obligations = db.execute(
        "SELECT count(*) FROM twin.obligation WHERE run_id=%s", (spec.run_id,)
    ).fetchone()
    assert obligations is not None and obligations[0] >= 3
    corrections = db.execute(
        "SELECT count(*) FROM twin.correction WHERE run_id=%s", (spec.run_id,)
    ).fetchone()
    assert corrections is not None and corrections[0] >= 2
    windows = db.execute(
        "SELECT count(*) FROM twin.feature_window WHERE run_id=%s", (spec.run_id,)
    ).fetchone()
    assert windows is not None and windows[0] >= 1
    gap = db.execute(
        "SELECT closed_at FROM twin.source_gap WHERE run_id=%s", (spec.run_id,)
    ).fetchone()
    assert gap is not None and gap[0] is not None


def test_postgres_correction_is_immutable(
    db_url: str, db: psycopg.Connection[tuple[object, ...]]
) -> None:
    spec = _spec()
    run = run_postgres(spec, db_url)
    correction = run.runtime_repository.list_corrections(spec.run_id)[0]
    with pytest.raises(psycopg.errors.RaiseException):
        db.execute(
            "UPDATE twin.correction SET reason='late' WHERE correction_id=%s",
            (correction.correction_id,),
        )
    with pytest.raises(psycopg.errors.RaiseException):
        db.execute(
            "DELETE FROM twin.correction WHERE correction_id=%s",
            (correction.correction_id,),
        )
