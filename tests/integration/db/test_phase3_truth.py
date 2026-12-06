from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import pytest

from immune.adapters.db.engine import create_database_engine
from immune.adapters.db.truth import PostgresTruthStore
from immune.domain.evaluation import (
    BalanceField,
    BalanceMutation,
    Episode,
    EpisodeArchetype,
    EpisodeSource,
    FailureArchetype,
    Injection,
    MutationReason,
    MutationSource,
    PhysicalBalanceRow,
    Severity,
)
from tests.integration.db.support import new_run_id

pytestmark = pytest.mark.db

START = datetime(2026, 3, 1, tzinfo=UTC)
TRUTH_HASH = "a" * 64


def _seed_run(db: psycopg.Connection[tuple[object, ...]], run_id: str) -> None:
    db.execute(
        """
        INSERT INTO sim_truth.run
            (run_id, scenario, seed, dataset_id, manifest_hash, split)
        VALUES (%s, 'unit', 1, 'ds-unit', %s, 'calibration')
        """,
        (run_id, "b" * 64),
    )


def _seed_episode(db: psycopg.Connection[tuple[object, ...]], run_id: str) -> UUID:
    episode_id = uuid4()
    db.execute(
        """
        INSERT INTO sim_truth.episode (
            episode_id, run_id, archetype, source, gtin, location_key, started_at,
            ended_at, severity, value_at_risk_cents, injection_id, tolerance_version,
            truth_hash
        ) VALUES (%s,%s,'phantom_receipt','injection','01234567890123','DOCK-1',
                  %s,%s,'medium',1000,%s,'tolerances.v1',%s)
        """,
        (
            episode_id,
            run_id,
            START,
            START + timedelta(hours=1),
            uuid4(),
            TRUTH_HASH,
        ),
    )
    return episode_id


def test_truth_relations_exist(db: psycopg.Connection[tuple[object, ...]]) -> None:
    for relation in (
        "sim_truth.run",
        "sim_truth.physical_balance",
        "sim_truth.physical_balance_event",
        "sim_truth.injection",
        "sim_truth.episode",
        "sim_truth.dataset_manifest",
    ):
        assert db.execute("SELECT to_regclass(%s)", (relation,)).fetchone()[0] is not None
    version = db.execute("SELECT version_num FROM alembic_version").fetchone()
    assert version is not None and version[0] >= "0013"


def test_engine_and_read_only_roles_cannot_read_truth(
    db: psycopg.Connection[tuple[object, ...]],
) -> None:
    for role in ("immune_app", "immune_readonly", "immune_control_writer", "immune_audit"):
        db.execute(f"SET ROLE {role}")
        try:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute("SELECT count(*) FROM sim_truth.episode").fetchone()
        finally:
            db.execute("RESET ROLE")


def test_eval_role_reads_and_simulator_writes(db: psycopg.Connection[tuple[object, ...]]) -> None:
    run_id = new_run_id("truth")
    _seed_run(db, run_id)
    episode_id = _seed_episode(db, run_id)
    db.execute("SET ROLE immune_eval")
    try:
        assert db.execute(
            "SELECT count(*) FROM sim_truth.episode WHERE run_id=%s", (run_id,)
        ).fetchone() == (1,)
    finally:
        db.execute("RESET ROLE")
    db.execute("SET ROLE immune_simulator")
    try:
        db.execute(
            """
            INSERT INTO sim_truth.injection (
                injection_id, run_id, archetype, gtin, location_key, started_at,
                ended_at, severity, value_at_risk_cents, parameters, tolerance_version,
                truth_hash
            ) VALUES (%s,%s,'phantom_receipt','01234567890123','DOCK-1',%s,%s,
                      'low',100,'{}'::jsonb,'tolerances.v1',%s)
            """,
            (uuid4(), run_id, START, START + timedelta(hours=1), TRUTH_HASH),
        )
    finally:
        db.execute("RESET ROLE")
    assert episode_id


def test_truth_rows_are_immutable(db: psycopg.Connection[tuple[object, ...]]) -> None:
    run_id = new_run_id("truth")
    _seed_run(db, run_id)
    episode_id = _seed_episode(db, run_id)
    with pytest.raises(psycopg.Error, match="SIM_TRUTH_IMMUTABLE"):
        db.execute(
            "UPDATE sim_truth.episode SET severity='high' WHERE episode_id=%s",
            (episode_id,),
        )
    with pytest.raises(psycopg.Error, match="SIM_TRUTH_IMMUTABLE"):
        db.execute("DELETE FROM sim_truth.episode WHERE episode_id=%s", (episode_id,))


def test_no_cross_schema_foreign_keys(db: psycopg.Connection[tuple[object, ...]]) -> None:
    rows = db.execute(
        """
        SELECT c.conname, target_ns.nspname
        FROM pg_constraint c
        JOIN pg_class source_table ON source_table.oid = c.conrelid
        JOIN pg_namespace source_ns ON source_ns.oid = source_table.relnamespace
        JOIN pg_class target_table ON target_table.oid = c.confrelid
        JOIN pg_namespace target_ns ON target_ns.oid = target_table.relnamespace
        WHERE source_ns.nspname = 'sim_truth' AND c.contype = 'f'
          AND target_ns.nspname <> 'sim_truth'
        """
    ).fetchall()
    assert rows == []


def test_postgres_truth_store_roundtrip(db_url: str) -> None:
    engine = create_database_engine(db_url)
    store = PostgresTruthStore(engine)
    run_id = new_run_id("truth-store")
    store.save_run(
        run_id=run_id,
        scenario="roundtrip",
        seed=1,
        dataset_id=f"ds-{uuid4().hex[:12]}",
        manifest_hash="c" * 64,
        split="calibration",
    )
    store.save_balances(
        (
            PhysicalBalanceRow(
                run_id=run_id,
                gtin="01234567890123",
                location_id="A-01",
                lot_id="LOT-1",
                qty=Decimal("10.000"),
            ),
        )
    )
    store.append_mutations(
        (
            BalanceMutation(
                mutation_id=uuid4(),
                run_id=run_id,
                source=MutationSource.PHYSICAL,
                occurred_at=START,
                gtin="01234567890123",
                location_id="A-01",
                lot_id="LOT-1",
                field=BalanceField.ON_HAND,
                delta=Decimal("10.000"),
                reason=MutationReason.OPENING,
            ),
        )
    )
    injection = Injection(
        injection_id=uuid4(),
        run_id=run_id,
        archetype=FailureArchetype.PHANTOM_RECEIPT,
        gtin="01234567890123",
        location_key="DOCK-1",
        lot_id="LOT-1",
        started_at=START,
        ended_at=START + timedelta(hours=1),
        severity=Severity.MEDIUM,
        value_at_risk_cents=1000,
        parameters={"qty": "10.000"},
        tolerance_version="tolerances.v1",
    )
    episode = Episode(
        episode_id=uuid4(),
        run_id=run_id,
        archetype=EpisodeArchetype.PHANTOM_RECEIPT,
        source=EpisodeSource.INJECTION,
        gtin="01234567890123",
        location_key="DOCK-1",
        lot_id="LOT-1",
        started_at=START,
        ended_at=START + timedelta(hours=1),
        severity=Severity.MEDIUM,
        value_at_risk_cents=1000,
        injection_id=injection.injection_id,
        tolerance_version="tolerances.v1",
    )
    store.append_injections((injection,))
    store.append_episodes((episode,))
    store.save_manifest(
        dataset_id=f"ds-{run_id}",
        run_id=run_id,
        manifest_hash="c" * 64,
        manifest=json.dumps({"manifest_version": 1}),
    )
    assert [row.canonical_dict() for row in store.load_injections(run_id)] == [
        injection.canonical_dict()
    ]
    assert [row.canonical_dict() for row in store.load_episodes(run_id)] == [
        episode.canonical_dict()
    ]


def test_migrate_check_includes_truth_relations() -> None:
    script = Path("scripts/migrate_check.py").read_text(encoding="utf-8")
    assert "sim_truth.episode" in script
    assert "sim_truth.injection" in script


def test_in_memory_and_postgres_parity(db_url: str, tmp_path: Path) -> None:
    from dataclasses import replace

    from immune.eval.config import (
        load_budget,
        load_noise,
        load_scenario,
        load_splits,
        load_tolerances,
    )
    from immune.eval.dataset import generate_dataset
    from immune.eval.harness import run_in_memory, run_postgres

    scenario = load_scenario(Path("configs/scenarios/eval_demo.yaml"))
    scenario = replace(scenario, run_id=new_run_id("eval-parity"), days=1)
    dataset = generate_dataset(
        scenario=scenario,
        noise=load_noise(Path("configs/noise/profile-clean.v1.yaml")),
        tolerances=load_tolerances(),
        budget=load_budget(),
        splits=load_splits(),
        out_root=tmp_path,
        code_version_value="test",
        cache=False,
    )
    memory = run_in_memory(dataset, tolerances=load_tolerances(), budget=load_budget())
    postgres = run_postgres(
        dataset,
        database_url=db_url,
        tolerances=load_tolerances(),
        budget=load_budget(),
    )
    assert memory.summary.action_log_hash == postgres.summary.action_log_hash
    assert memory.summary.state_hash == postgres.summary.state_hash
    assert memory.metrics.to_dict() == postgres.metrics.to_dict()
