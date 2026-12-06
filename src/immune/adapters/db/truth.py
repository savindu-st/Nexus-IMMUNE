"""PostgreSQL implementation of the sealed ``sim_truth`` store (TR1-TR6)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import Engine, text

from immune.application.canonical import canonical_json, sha256_hex
from immune.application.ports import TruthStore
from immune.domain.evaluation import (
    BalanceMutation,
    Episode,
    EpisodeArchetype,
    EpisodeSource,
    FailureArchetype,
    Injection,
    PhysicalBalanceRow,
    Severity,
)


def _truth_hash(value: object) -> str:
    return sha256_hex(canonical_json(value))


class PostgresTruthStore(TruthStore):
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def save_run(
        self,
        *,
        run_id: str,
        scenario: str,
        seed: int,
        dataset_id: str,
        manifest_hash: str,
        split: str,
    ) -> None:
        with self._engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO sim_truth.run
                        (run_id, scenario, seed, dataset_id, manifest_hash, split)
                    VALUES (:run_id, :scenario, :seed, :dataset_id, :manifest_hash, :split)
                    ON CONFLICT (run_id) DO NOTHING
                    """
                ),
                {
                    "run_id": run_id,
                    "scenario": scenario,
                    "seed": seed,
                    "dataset_id": dataset_id,
                    "manifest_hash": manifest_hash,
                    "split": split,
                },
            )

    def save_balances(self, rows: Sequence[PhysicalBalanceRow]) -> None:
        with self._engine.begin() as connection:
            for row in rows:
                connection.execute(
                    text(
                        """
                        INSERT INTO sim_truth.physical_balance
                            (run_id, gtin, location_id, lot_id, qty, allocated, version)
                        VALUES (:run_id, :gtin, :location_id, :lot_id, :qty, :allocated, 0)
                        ON CONFLICT (run_id, gtin, location_id, lot_id) DO UPDATE SET
                            qty = EXCLUDED.qty,
                            allocated = EXCLUDED.allocated,
                            version = sim_truth.physical_balance.version + 1,
                            updated_at = now()
                        """
                    ),
                    {
                        "run_id": row.run_id,
                        "gtin": row.gtin,
                        "location_id": row.location_id,
                        "lot_id": row.lot_id,
                        "qty": str(row.qty),
                        "allocated": str(row.allocated),
                    },
                )

    def append_mutations(self, rows: Sequence[object]) -> None:
        with self._engine.begin() as connection:
            for row in rows:
                mutation = row
                if not isinstance(mutation, BalanceMutation):
                    raise TypeError("append_mutations expects BalanceMutation rows")
                connection.execute(
                    text(
                        """
                        INSERT INTO sim_truth.physical_balance_event
                            (mutation_id, run_id, source, occurred_at, gtin, location_id,
                             lot_id, field, delta, reason, injection_id, serial)
                        VALUES (:mutation_id, :run_id, :source, :occurred_at, :gtin,
                                :location_id, :lot_id, :field, :delta, :reason,
                                :injection_id, :serial)
                        ON CONFLICT (mutation_id) DO NOTHING
                        """
                    ),
                    {
                        "mutation_id": str(mutation.mutation_id),
                        "run_id": mutation.run_id,
                        "source": mutation.source.value,
                        "occurred_at": mutation.occurred_at,
                        "gtin": mutation.gtin,
                        "location_id": mutation.location_id,
                        "lot_id": mutation.lot_id,
                        "field": mutation.field.value,
                        "delta": str(mutation.delta),
                        "reason": mutation.reason.value,
                        "injection_id": (
                            str(mutation.injection_id) if mutation.injection_id else None
                        ),
                        "serial": mutation.serial,
                    },
                )

    def append_injections(self, rows: Sequence[Injection]) -> None:
        with self._engine.begin() as connection:
            for row in rows:
                connection.execute(
                    text(
                        """
                        INSERT INTO sim_truth.injection
                            (injection_id, run_id, archetype, gtin, location_key, lot_id,
                             serial, started_at, ended_at, severity, value_at_risk_cents,
                             parameters, tolerance_version, truth_hash)
                        VALUES (:injection_id, :run_id, :archetype, :gtin, :location_key,
                                :lot_id, :serial, :started_at, :ended_at, :severity,
                                :value_at_risk_cents, CAST(:parameters AS jsonb),
                                :tolerance_version, :truth_hash)
                        ON CONFLICT (injection_id) DO NOTHING
                        """
                    ),
                    {
                        "injection_id": str(row.injection_id),
                        "run_id": row.run_id,
                        "archetype": row.archetype.value,
                        "gtin": row.gtin,
                        "location_key": row.location_key,
                        "lot_id": row.lot_id,
                        "serial": row.serial,
                        "started_at": row.started_at,
                        "ended_at": row.ended_at,
                        "severity": row.severity.value,
                        "value_at_risk_cents": row.value_at_risk_cents,
                        "parameters": json.dumps(dict(row.parameters), sort_keys=True),
                        "tolerance_version": row.tolerance_version,
                        "truth_hash": _truth_hash(row.canonical_dict()),
                    },
                )

    def append_episodes(self, rows: Sequence[Episode]) -> None:
        with self._engine.begin() as connection:
            for row in rows:
                connection.execute(
                    text(
                        """
                        INSERT INTO sim_truth.episode
                            (episode_id, run_id, archetype, source, gtin, location_key,
                             lot_id, serial, started_at, ended_at, severity,
                             value_at_risk_cents, injection_id, tolerance_version, truth_hash)
                        VALUES (:episode_id, :run_id, :archetype, :source, :gtin,
                                :location_key, :lot_id, :serial, :started_at, :ended_at,
                                :severity, :value_at_risk_cents, :injection_id,
                                :tolerance_version, :truth_hash)
                        ON CONFLICT (episode_id) DO NOTHING
                        """
                    ),
                    {
                        "episode_id": str(row.episode_id),
                        "run_id": row.run_id,
                        "archetype": row.archetype.value,
                        "source": row.source.value,
                        "gtin": row.gtin,
                        "location_key": row.location_key,
                        "lot_id": row.lot_id,
                        "serial": row.serial,
                        "started_at": row.started_at,
                        "ended_at": row.ended_at,
                        "severity": row.severity.value,
                        "value_at_risk_cents": row.value_at_risk_cents,
                        "injection_id": str(row.injection_id) if row.injection_id else None,
                        "tolerance_version": row.tolerance_version,
                        "truth_hash": _truth_hash(row.canonical_dict()),
                    },
                )

    def save_manifest(
        self,
        *,
        dataset_id: str,
        run_id: str,
        manifest_hash: str,
        manifest: str,
    ) -> None:
        with self._engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO sim_truth.dataset_manifest
                        (dataset_id, run_id, manifest_hash, manifest)
                    VALUES (:dataset_id, :run_id, :manifest_hash, CAST(:manifest AS jsonb))
                    ON CONFLICT (dataset_id) DO NOTHING
                    """
                ),
                {
                    "dataset_id": dataset_id,
                    "run_id": run_id,
                    "manifest_hash": manifest_hash,
                    "manifest": manifest,
                },
            )

    def load_episodes(self, run_id: str) -> Sequence[Episode]:
        with self._engine.connect() as connection:
            rows = connection.execute(
                text(
                    """
                    SELECT episode_id, run_id, archetype, source, gtin, location_key,
                           lot_id, serial, started_at, ended_at, severity,
                           value_at_risk_cents, injection_id, tolerance_version
                    FROM sim_truth.episode WHERE run_id = :run_id
                    ORDER BY started_at, episode_id
                    """
                ),
                {"run_id": run_id},
            ).mappings()
            return tuple(
                Episode(
                    episode_id=UUID(str(row["episode_id"])),
                    run_id=str(row["run_id"]),
                    archetype=EpisodeArchetype(str(row["archetype"])),
                    source=EpisodeSource(str(row["source"])),
                    gtin=str(row["gtin"]),
                    location_key=str(row["location_key"]),
                    lot_id=str(row["lot_id"]) if row["lot_id"] else None,
                    serial=str(row["serial"]) if row["serial"] else None,
                    started_at=_ensure(row["started_at"]),
                    ended_at=_ensure(row["ended_at"]),
                    severity=Severity(str(row["severity"])),
                    value_at_risk_cents=int(row["value_at_risk_cents"]),
                    injection_id=(UUID(str(row["injection_id"])) if row["injection_id"] else None),
                    tolerance_version=str(row["tolerance_version"]),
                )
                for row in rows
            )

    def load_injections(self, run_id: str) -> Sequence[Injection]:
        with self._engine.connect() as connection:
            rows = connection.execute(
                text(
                    """
                    SELECT injection_id, run_id, archetype, gtin, location_key, lot_id,
                           serial, started_at, ended_at, severity, value_at_risk_cents,
                           parameters, tolerance_version
                    FROM sim_truth.injection WHERE run_id = :run_id
                    ORDER BY started_at, injection_id
                    """
                ),
                {"run_id": run_id},
            ).mappings()
            return tuple(
                Injection(
                    injection_id=UUID(str(row["injection_id"])),
                    run_id=str(row["run_id"]),
                    archetype=FailureArchetype(str(row["archetype"])),
                    gtin=str(row["gtin"]),
                    location_key=str(row["location_key"]),
                    lot_id=str(row["lot_id"]) if row["lot_id"] else None,
                    serial=str(row["serial"]) if row["serial"] else None,
                    started_at=_ensure(row["started_at"]),
                    ended_at=_ensure(row["ended_at"]) if row["ended_at"] else None,
                    severity=Severity(str(row["severity"])),
                    value_at_risk_cents=int(row["value_at_risk_cents"]),
                    parameters={
                        str(key): str(value) for key, value in dict(row["parameters"] or {}).items()
                    },
                    tolerance_version=str(row["tolerance_version"]),
                )
                for row in rows
            )


def _ensure(value: object) -> datetime:
    from immune.domain.time import ensure_utc

    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return ensure_utc(parsed)
    # psycopg returns timestamptz in the session timezone; the domain requires UTC.
    return ensure_utc(parsed.astimezone(UTC))


__all__ = ["PostgresTruthStore"]
