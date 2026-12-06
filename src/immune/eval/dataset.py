"""Parquet dataset generation, manifest and cache (Phase 3, D3.5/HARN3).

The dataset is generated once per ``(scenario, seed, noise profile, split, code version)``.
Its manifest carries a SHA-256 for each immutable file and a truth hash over the canonical
injection and episode rows. Reusing a cached dataset never regenerates it.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from immune.adapters.simulator.world import (
    TimedWorldEvent,
    WorldSpec,
    WorldStream,
    build_world,
)
from immune.application.canonical import canonical_json
from immune.domain.evaluation import (
    BalanceField,
    BalanceMutation,
    BudgetPolicy,
    Episode,
    EpisodeArchetype,
    EpisodeSource,
    EvaluationScenario,
    FailureArchetype,
    Injection,
    MutationReason,
    MutationSource,
    NoiseProfile,
    PhysicalBalanceRow,
    Severity,
    TolerancePolicy,
    dataset_id_for,
)
from immune.domain.events import parse_event
from immune.domain.time import ensure_utc, format_utc
from immune.eval.config import (
    ROOT,
    budget_hash,
    noise_profile_hash,
    scenario_hash,
    split_hash,
)
from immune.eval.manifest import (
    DatasetFile,
    DatasetManifest,
    code_version,
    dependency_lock_hash,
    hash_config,
    hash_file,
    read_dataset_manifest,
    write_dataset_manifest,
)
from immune.eval.parquet import Column, read_rows, write_parquet
from immune.eval.truth import (
    compute_all_truth_episodes,
    truth_hash,
)

EVENTS_FILE = "events.parquet"
PHYSICAL_BALANCE_FILE = "physical_balance.parquet"
PHYSICAL_EVENT_FILE = "physical_balance_event.parquet"
INJECTIONS_FILE = "injections.parquet"
EPISODES_FILE = "episodes.parquet"
CONFIG_FILE = "config.json"
MANIFEST_FILE = "manifest.json"

_EVENT_COLUMNS: tuple[Column, ...] = (
    ("arrival_at", "VARCHAR"),
    ("event_id", "VARCHAR"),
    ("run_id", "VARCHAR"),
    ("event_type", "VARCHAR"),
    ("event_class", "VARCHAR"),
    ("occurred_at", "VARCHAR"),
    ("source_id", "VARCHAR"),
    ("source_seq", "BIGINT"),
    ("event_json", "VARCHAR"),
)
_BALANCE_COLUMNS: tuple[Column, ...] = (
    ("run_id", "VARCHAR"),
    ("gtin", "VARCHAR"),
    ("location_id", "VARCHAR"),
    ("lot_id", "VARCHAR"),
    ("qty", "VARCHAR"),
    ("allocated", "VARCHAR"),
)
_MUTATION_COLUMNS: tuple[Column, ...] = (
    ("mutation_id", "VARCHAR"),
    ("run_id", "VARCHAR"),
    ("source", "VARCHAR"),
    ("occurred_at", "VARCHAR"),
    ("gtin", "VARCHAR"),
    ("location_id", "VARCHAR"),
    ("lot_id", "VARCHAR"),
    ("field", "VARCHAR"),
    ("delta", "VARCHAR"),
    ("reason", "VARCHAR"),
    ("injection_id", "VARCHAR"),
    ("serial", "VARCHAR"),
)
_INJECTION_COLUMNS: tuple[Column, ...] = (
    ("injection_id", "VARCHAR"),
    ("run_id", "VARCHAR"),
    ("archetype", "VARCHAR"),
    ("gtin", "VARCHAR"),
    ("location_key", "VARCHAR"),
    ("lot_id", "VARCHAR"),
    ("serial", "VARCHAR"),
    ("started_at", "VARCHAR"),
    ("ended_at", "VARCHAR"),
    ("severity", "VARCHAR"),
    ("value_at_risk_cents", "BIGINT"),
    ("parameters", "VARCHAR"),
    ("tolerance_version", "VARCHAR"),
)
_EPISODE_COLUMNS: tuple[Column, ...] = (
    ("episode_id", "VARCHAR"),
    ("run_id", "VARCHAR"),
    ("archetype", "VARCHAR"),
    ("source", "VARCHAR"),
    ("gtin", "VARCHAR"),
    ("location_key", "VARCHAR"),
    ("lot_id", "VARCHAR"),
    ("serial", "VARCHAR"),
    ("started_at", "VARCHAR"),
    ("ended_at", "VARCHAR"),
    ("severity", "VARCHAR"),
    ("value_at_risk_cents", "BIGINT"),
    ("injection_id", "VARCHAR"),
    ("tolerance_version", "VARCHAR"),
)


@dataclass(frozen=True, slots=True)
class DatasetBundle:
    directory: Path
    manifest: DatasetManifest
    scenario: EvaluationScenario
    noise: NoiseProfile
    zones: Mapping[str, str]
    stream: WorldStream
    initial_balances: tuple[PhysicalBalanceRow, ...]
    physical_balances: tuple[PhysicalBalanceRow, ...]
    mutations: tuple[BalanceMutation, ...]
    injections: tuple[Injection, ...]
    episodes: tuple[Episode, ...]

    @property
    def dataset_id(self) -> str:
        return self.manifest.dataset_id

    @property
    def run_id(self) -> str:
        return self.manifest.run_id


def _parse_datetime(raw: str) -> datetime:
    return ensure_utc(datetime.fromisoformat(raw.replace("Z", "+00:00")))


def _event_rows(events: tuple[TimedWorldEvent, ...]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for timed in events:
        payload = timed.event.model_dump(mode="python")
        rows.append(
            {
                "arrival_at": format_utc(timed.arrival_at),
                "event_id": str(timed.event.event_id),
                "run_id": timed.event.run_id,
                "event_type": timed.event.type.value,
                "event_class": timed.event.event_class.value,
                "occurred_at": format_utc(timed.event.occurred_at),
                "source_id": timed.event.source_id,
                "source_seq": int(timed.event.source_seq),
                "event_json": canonical_json(payload).decode("utf-8"),
            }
        )
    return rows


def _balance_rows(rows: tuple[PhysicalBalanceRow, ...]) -> list[dict[str, Any]]:
    return [
        {
            "run_id": row.run_id,
            "gtin": row.gtin,
            "location_id": row.location_id,
            "lot_id": row.lot_id,
            "qty": f"{row.qty:.3f}",
            "allocated": f"{row.allocated:.3f}",
        }
        for row in rows
    ]


def _mutation_rows(rows: tuple[BalanceMutation, ...]) -> list[dict[str, Any]]:
    return [
        {
            "mutation_id": str(row.mutation_id),
            "run_id": row.run_id,
            "source": row.source.value,
            "occurred_at": format_utc(row.occurred_at),
            "gtin": row.gtin,
            "location_id": row.location_id,
            "lot_id": row.lot_id,
            "field": row.field.value,
            "delta": f"{row.delta:.3f}",
            "reason": row.reason.value,
            "injection_id": str(row.injection_id) if row.injection_id else None,
            "serial": row.serial,
        }
        for row in rows
    ]


def _injection_rows(rows: tuple[Injection, ...]) -> list[dict[str, Any]]:
    return [
        {
            "injection_id": str(row.injection_id),
            "run_id": row.run_id,
            "archetype": row.archetype.value,
            "gtin": row.gtin,
            "location_key": row.location_key,
            "lot_id": row.lot_id,
            "serial": row.serial,
            "started_at": format_utc(row.started_at),
            "ended_at": format_utc(row.ended_at) if row.ended_at else None,
            "severity": row.severity.value,
            "value_at_risk_cents": row.value_at_risk_cents,
            "parameters": json.dumps(dict(row.parameters), sort_keys=True),
            "tolerance_version": row.tolerance_version,
        }
        for row in rows
    ]


def _episode_rows(rows: tuple[Episode, ...]) -> list[dict[str, Any]]:
    return [
        {
            "episode_id": str(row.episode_id),
            "run_id": row.run_id,
            "archetype": row.archetype.value,
            "source": row.source.value,
            "gtin": row.gtin,
            "location_key": row.location_key,
            "lot_id": row.lot_id,
            "serial": row.serial,
            "started_at": format_utc(row.started_at),
            "ended_at": format_utc(row.ended_at),
            "severity": row.severity.value,
            "value_at_risk_cents": row.value_at_risk_cents,
            "injection_id": str(row.injection_id) if row.injection_id else None,
            "tolerance_version": row.tolerance_version,
        }
        for row in rows
    ]


def generate_dataset(
    *,
    scenario: EvaluationScenario,
    noise: NoiseProfile,
    tolerances: TolerancePolicy,
    budget: BudgetPolicy,
    splits: Any,
    out_root: Path,
    code_version_value: str | None = None,
    cache: bool = True,
) -> DatasetBundle:
    code = code_version_value or code_version()
    scenario_digest = scenario_hash(scenario)
    noise_digest = noise_profile_hash(noise)
    split_digest = split_hash(splits)
    dataset_id = dataset_id_for(
        scenario_hash=scenario_digest,
        seed=scenario.seed,
        noise_profile_hash=noise_digest,
        split=scenario.split,
        code_version=code,
    )
    directory = out_root / dataset_id
    manifest_path = directory / MANIFEST_FILE
    if cache and manifest_path.exists():
        return load_dataset(directory)
    directory.mkdir(parents=True, exist_ok=True)
    world = build_world(scenario, noise)
    episodes = compute_all_truth_episodes(
        scenario=scenario,
        initial_balances=world.initial_balances,
        mutations=world.mutations,
        injections=world.injections,
        tolerances=tolerances,
        zones=world.zones,
    )
    files: list[DatasetFile] = []
    event_rows = _event_rows(world.stream.events)
    files.append(
        DatasetFile(
            path=EVENTS_FILE,
            rows=write_parquet(directory / EVENTS_FILE, _EVENT_COLUMNS, event_rows),
            sha256="",
            schema_version=1,
        )
    )
    balance_rows = _balance_rows(world.physical_balances)
    files.append(
        DatasetFile(
            path=PHYSICAL_BALANCE_FILE,
            rows=write_parquet(directory / PHYSICAL_BALANCE_FILE, _BALANCE_COLUMNS, balance_rows),
            sha256="",
            schema_version=1,
        )
    )
    mutation_rows = _mutation_rows(world.mutations)
    files.append(
        DatasetFile(
            path=PHYSICAL_EVENT_FILE,
            rows=write_parquet(directory / PHYSICAL_EVENT_FILE, _MUTATION_COLUMNS, mutation_rows),
            sha256="",
            schema_version=1,
        )
    )
    injection_rows = _injection_rows(world.injections)
    files.append(
        DatasetFile(
            path=INJECTIONS_FILE,
            rows=write_parquet(directory / INJECTIONS_FILE, _INJECTION_COLUMNS, injection_rows),
            sha256="",
            schema_version=1,
        )
    )
    episode_rows = _episode_rows(episodes)
    files.append(
        DatasetFile(
            path=EPISODES_FILE,
            rows=write_parquet(directory / EPISODES_FILE, _EPISODE_COLUMNS, episode_rows),
            sha256="",
            schema_version=1,
        )
    )
    config_payload = {
        "scenario": scenario.canonical_dict(),
        "noise": json.loads(canonical_json(noise.canonical_dict())),
        "zones": dict(sorted(world.zones.items())),
    }
    (directory / CONFIG_FILE).write_text(
        json.dumps(config_payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    files.append(
        DatasetFile(
            path=CONFIG_FILE,
            rows=1,
            sha256=hash_file(directory / CONFIG_FILE),
            schema_version=1,
        )
    )
    files = [
        DatasetFile(
            path=entry.path,
            rows=entry.rows,
            sha256=(entry.sha256 if entry.sha256 else hash_file(directory / entry.path)),
            schema_version=entry.schema_version,
        )
        for entry in files
    ]
    manifest = DatasetManifest(
        dataset_id=dataset_id,
        run_id=scenario.run_id,
        scenario=scenario.name,
        scenario_hash=scenario_digest,
        seed=scenario.seed,
        split=scenario.split,
        noise_profile=noise.version,
        noise_profile_version=noise.version,
        noise_profile_hash=noise_digest,
        config_hash=hash_config(config_payload),
        split_hash=split_digest,
        tolerance_version=tolerances.version,
        budget_hash=budget_hash(budget),
        code_version=code,
        dependency_lock_hash=dependency_lock_hash(ROOT / "uv.lock"),
        event_count=len(world.stream.events),
        tick_count=(scenario.days * 24 * 60) // scenario.tick_minutes + 1,
        injection_count=len(world.injections),
        episode_count=len(episodes),
        files=tuple(files),
        truth_hash=truth_hash(world.injections, episodes),
        source_sequences={
            source: max(
                (
                    timed.event.source_seq
                    for timed in world.stream.events
                    if timed.event.source_id == source
                ),
                default=0,
            )
            for source in ("wms.receiving", "wms.picking", "sensor.cold")
        },
        feature_schema_versions={"features.phase2": 1},
        feature_window_versions={"hourly": 1},
    )
    write_dataset_manifest(manifest, manifest_path)
    return load_dataset(directory)


def _verify_files(directory: Path, manifest: DatasetManifest) -> None:
    for entry in manifest.files:
        path = directory / entry.path
        if not path.exists():
            raise FileNotFoundError(f"dataset file missing: {path}")
        actual = hash_file(path)
        if actual != entry.sha256:
            raise ValueError(
                f"dataset file hash mismatch for {entry.path}: {actual} != {entry.sha256}"
            )


def load_dataset(directory: Path) -> DatasetBundle:
    manifest = read_dataset_manifest(directory / MANIFEST_FILE)
    _verify_files(directory, manifest)
    config_payload = json.loads((directory / CONFIG_FILE).read_text(encoding="utf-8"))
    scenario = EvaluationScenario.from_mapping(config_payload["scenario"])
    noise = NoiseProfile.from_mapping(config_payload["noise"])
    zones = {str(key): str(value) for key, value in config_payload["zones"].items()}
    event_rows = read_rows(directory / EVENTS_FILE)
    events = tuple(
        TimedWorldEvent(
            # Canonical evaluation replays at the event's occurrence time. The stored
            # arrival time remains in events.parquet for provenance; using it here would
            # let the clock emit future ticks before an earlier-occurring data event.
            arrival_at=_parse_datetime(str(row["occurred_at"])),
            event=parse_event(json.loads(str(row["event_json"]))),
        )
        for row in event_rows
    )
    # Evaluation replays in canonical order. Phase 2 already exercises arrival disorder;
    # loading the immutable dataset in canonical order keeps the 120-day run inside its
    # performance budget without changing the canonical result.
    events = tuple(
        sorted(
            events,
            key=lambda row: (
                row.event.occurred_at,
                row.event.source_id,
                row.event.source_seq,
                str(row.event.event_id),
            ),
        )
    )
    balance_rows = read_rows(
        directory / PHYSICAL_BALANCE_FILE,
        order_by="gtin, location_id, lot_id",
    )
    final_balances = tuple(
        PhysicalBalanceRow(
            run_id=str(row["run_id"]),
            gtin=str(row["gtin"]),
            location_id=str(row["location_id"]),
            lot_id=str(row["lot_id"]),
            qty=Decimal(str(row["qty"])),
            allocated=Decimal(str(row["allocated"])),
        )
        for row in balance_rows
    )
    mutations = tuple(
        BalanceMutation(
            mutation_id=UUID(str(row["mutation_id"])),
            run_id=str(row["run_id"]),
            source=MutationSource(str(row["source"])),
            occurred_at=_parse_datetime(str(row["occurred_at"])),
            gtin=str(row["gtin"]),
            location_id=str(row["location_id"]),
            lot_id=str(row["lot_id"]),
            field=BalanceField(str(row["field"])),
            delta=Decimal(str(row["delta"])),
            reason=MutationReason(str(row["reason"])),
            injection_id=(UUID(str(row["injection_id"])) if row["injection_id"] else None),
            serial=str(row["serial"]) if row["serial"] else None,
        )
        for row in read_rows(
            directory / PHYSICAL_EVENT_FILE,
            order_by="occurred_at, mutation_id",
        )
    )
    initial_map = {(row.gtin, row.location_id, row.lot_id): row.qty for row in final_balances}
    for mutation in mutations:
        if mutation.source is MutationSource.PHYSICAL and mutation.field is BalanceField.ON_HAND:
            key = (mutation.gtin, mutation.location_id, mutation.lot_id)
            initial_map[key] = initial_map.get(key, Decimal("0.000")) - mutation.delta
    initial_balances = tuple(
        PhysicalBalanceRow(
            run_id=scenario.run_id,
            gtin=gtin,
            location_id=location,
            lot_id=lot,
            qty=qty.quantize(Decimal("0.001")),
        )
        for (gtin, location, lot), qty in sorted(initial_map.items())
    )
    injections = tuple(
        Injection(
            injection_id=UUID(str(row["injection_id"])),
            run_id=str(row["run_id"]),
            archetype=FailureArchetype(str(row["archetype"])),
            gtin=str(row["gtin"]),
            location_key=str(row["location_key"]),
            lot_id=str(row["lot_id"]) if row["lot_id"] else None,
            serial=str(row["serial"]) if row["serial"] else None,
            started_at=_parse_datetime(str(row["started_at"])),
            ended_at=(_parse_datetime(str(row["ended_at"])) if row["ended_at"] else None),
            severity=Severity(str(row["severity"])),
            value_at_risk_cents=int(row["value_at_risk_cents"]),
            parameters={
                str(key): str(value) for key, value in json.loads(str(row["parameters"])).items()
            },
            tolerance_version=str(row["tolerance_version"]),
        )
        for row in read_rows(
            directory / INJECTIONS_FILE,
            order_by="started_at, injection_id",
        )
    )
    episodes = tuple(
        Episode(
            episode_id=UUID(str(row["episode_id"])),
            run_id=str(row["run_id"]),
            archetype=EpisodeArchetype(str(row["archetype"])),
            source=EpisodeSource(str(row["source"])),
            gtin=str(row["gtin"]),
            location_key=str(row["location_key"]),
            lot_id=str(row["lot_id"]) if row["lot_id"] else None,
            serial=str(row["serial"]) if row["serial"] else None,
            started_at=_parse_datetime(str(row["started_at"])),
            ended_at=_parse_datetime(str(row["ended_at"])),
            severity=Severity(str(row["severity"])),
            value_at_risk_cents=int(row["value_at_risk_cents"]),
            injection_id=(UUID(str(row["injection_id"])) if row["injection_id"] else None),
            tolerance_version=str(row["tolerance_version"]),
        )
        for row in read_rows(
            directory / EPISODES_FILE,
            order_by="started_at, episode_id",
        )
    )
    stream = WorldStream(
        spec=WorldSpec(
            start=scenario.start,
            tick_minutes=scenario.tick_minutes,
            horizon_hours=scenario.horizon_hours,
        ),
        events=events,
        scenario=scenario,
        noise=noise,
    )
    return DatasetBundle(
        directory=directory,
        manifest=manifest,
        scenario=scenario,
        noise=noise,
        zones=zones,
        stream=stream,
        initial_balances=initial_balances,
        physical_balances=final_balances,
        mutations=mutations,
        injections=injections,
        episodes=episodes,
    )


__all__ = [
    "CONFIG_FILE",
    "EPISODES_FILE",
    "EVENTS_FILE",
    "INJECTIONS_FILE",
    "MANIFEST_FILE",
    "PHYSICAL_BALANCE_FILE",
    "PHYSICAL_EVENT_FILE",
    "DatasetBundle",
    "generate_dataset",
    "load_dataset",
]
