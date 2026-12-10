"""Demo dataset orchestration: seed, catalog, replay source and player loop (Phase 8).

This module composes the Phase 3 simulator/evaluation code with the demo adapters. It is a
top-level package rather than an adapter so the import-linter rule ``adapters do not import
evaluation`` stays true.
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from immune.adapters.demo_runtime import (
    DEFAULT_STATE_DIR,
    GatewayEventSubmitter,
    JsonScenarioStateStore,
    RunRewriter,
)
from immune.application.scenario_player import (
    PlayerStatus,
    ScenarioEvent,
    ScenarioPlayer,
    ScenarioState,
)
from immune.eval.config import (
    DEFAULT_BUDGET,
    DEFAULT_NOISE,
    DEFAULT_SPLITS,
    DEFAULT_TOLERANCES,
    ROOT,
    load_budget,
    load_noise,
    load_scenario,
    load_splits,
    load_tolerances,
)
from immune.eval.dataset import generate_dataset, load_dataset


@dataclass(frozen=True, slots=True)
class DemoManifest:
    scenario_id: str
    scenario_file: str
    dataset_directory: str
    run_id: str
    seed: int
    event_count: int
    truth_hash: str
    manifest_hash: str
    code_version: str
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "scenario_file": self.scenario_file,
            "dataset_directory": self.dataset_directory,
            "run_id": self.run_id,
            "seed": self.seed,
            "event_count": self.event_count,
            "truth_hash": self.truth_hash,
            "manifest_hash": self.manifest_hash,
            "code_version": self.code_version,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> DemoManifest:
        return cls(
            scenario_id=str(raw["scenario_id"]),
            scenario_file=str(raw["scenario_file"]),
            dataset_directory=str(raw["dataset_directory"]),
            run_id=str(raw["run_id"]),
            seed=int(raw["seed"]),
            event_count=int(raw["event_count"]),
            truth_hash=str(raw["truth_hash"]),
            manifest_hash=str(raw["manifest_hash"]),
            code_version=str(raw["code_version"]),
            created_at=str(raw["created_at"]),
        )


def scenario_id_for(path: Path) -> str:
    return Path(path).stem


def scenario_catalog(directory: Path | None = None) -> dict[str, dict[str, Any]]:
    """Describe the committed demo scenarios without loading the full dataset."""
    root = (
        Path(directory)
        if directory is not None
        else Path(os.getenv("IMMUNE_SCENARIO_DIR") or "configs/scenarios")
    )
    catalog: dict[str, dict[str, Any]] = {}
    for path in sorted(root.glob("demo_*.yaml")):
        scenario = load_scenario(path)
        catalog[scenario_id_for(path)] = {
            "scenario_id": scenario_id_for(path),
            "name": scenario.name,
            "run_id": scenario.run_id,
            "seed": scenario.seed,
            "days": scenario.days,
            "tick_minutes": scenario.tick_minutes,
            "split": scenario.split,
            "noise_profile": scenario.noise_profile,
            "archetypes": [item.value for item in scenario.archetypes],
            "injections_per_archetype": scenario.injections_per_archetype,
            "path": str(path),
        }
    return catalog


def seed_scenario(
    *,
    scenario_path: Path,
    out_root: Path,
    noise_path: Path | None = None,
) -> DemoManifest:
    scenario = load_scenario(scenario_path)
    if noise_path is not None:
        from dataclasses import replace

        scenario = replace(scenario, noise_profile=noise_path.stem)
    elif scenario.noise_profile:
        candidate = ROOT / "configs" / "noise" / f"{scenario.noise_profile}.yaml"
        if candidate.is_file():
            noise_path = candidate
    noise = load_noise(noise_path or DEFAULT_NOISE)
    dataset = generate_dataset(
        scenario=scenario,
        noise=noise,
        tolerances=load_tolerances(DEFAULT_TOLERANCES),
        budget=load_budget(DEFAULT_BUDGET),
        splits=load_splits(DEFAULT_SPLITS),
        out_root=Path(out_root) / "datasets",
        cache=True,
    )
    directory = Path(out_root) / "scenarios"
    directory.mkdir(parents=True, exist_ok=True)
    manifest = DemoManifest(
        scenario_id=scenario_id_for(scenario_path),
        scenario_file=str(Path(scenario_path)),
        dataset_directory=dataset.directory.name,
        run_id=dataset.run_id,
        seed=scenario.seed,
        event_count=dataset.manifest.event_count,
        truth_hash=dataset.manifest.truth_hash or "",
        manifest_hash=dataset.manifest.manifest_hash(),
        code_version=dataset.manifest.code_version,
        created_at=datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
    )
    (directory / f"{manifest.scenario_id}.json").write_text(
        json.dumps(manifest.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    index = Path(out_root) / "index.json"
    existing: dict[str, Any] = {}
    if index.is_file():
        existing = json.loads(index.read_text(encoding="utf-8"))
    existing[manifest.scenario_id] = manifest.to_dict()
    index.write_text(json.dumps(existing, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


class DemoDatasetSource:
    """Resolve a seeded scenario manifest and return ordered simulated events."""

    def __init__(self, out_root: Path) -> None:
        self._root = Path(out_root)
        self._index_path = self._root / "index.json"

    def manifests(self) -> dict[str, dict[str, Any]]:
        if not self._index_path.is_file():
            return {}
        raw = json.loads(self._index_path.read_text(encoding="utf-8"))
        return (
            {str(key): dict(value) for key, value in raw.items()} if isinstance(raw, dict) else {}
        )

    def events(self, scenario_id: str) -> tuple[ScenarioEvent, ...]:
        manifest = self.manifests().get(scenario_id)
        if manifest is None:
            raise LookupError(f"scenario {scenario_id!r} has not been seeded")
        directory = self._root / "datasets" / str(manifest["dataset_directory"])
        bundle = load_dataset(directory)
        base = bundle.stream.events[0].arrival_at if bundle.stream.events else bundle.scenario.start
        rows: list[ScenarioEvent] = []
        for timed in bundle.stream.events:
            rows.append(
                ScenarioEvent(
                    event=timed.event,
                    arrival_at=timed.arrival_at,
                    simulated_offset_seconds=max(0.0, (timed.arrival_at - base).total_seconds()),
                )
            )
        rows.sort(key=lambda row: (row.arrival_at, row.event.source_id, row.event.source_seq))
        return tuple(rows)


def _anchor_completed_run(run_id: str, *, sink_path: Path) -> None:
    """Write one audit anchor for a completed demo run; safe to call repeatedly."""
    database_url = os.getenv("IMMUNE_DATABASE_URL")
    if not database_url:
        return
    from immune.adapters.audit_sinks import FileAnchorSink
    from immune.adapters.clock.system import SystemClock
    from immune.adapters.db.audit_anchor import PostgresAuditAnchorRepository
    from immune.adapters.db.engine import create_database_engine
    from immune.adapters.db.triage import PostgresAuditRepository
    from immune.application.audit_anchor import AuditAnchorService
    from immune.domain.audit import AnchorSink

    engine = create_database_engine(database_url)
    try:
        audit = PostgresAuditRepository(engine)
        anchors = PostgresAuditAnchorRepository(engine)
        head = audit.head_hash(run_id)
        latest = anchors.latest(run_id)
        if head is None or (latest is not None and latest.head_hash == head):
            return
        service = AuditAnchorService(
            audit_repository=audit,
            anchor_repository=anchors,
            clock=SystemClock(),
        )
        service.anchor(
            run_id,
            sink=AnchorSink.FILE,
            sink_writer=FileAnchorSink(sink_path),
        )
    finally:
        engine.dispose()


def play(
    *,
    out_root: Path,
    query_url: str,
    scenario_id: str | None,
    state_dir: Path,
    default_run_id: str | None = None,
    auto_start: bool = True,
    poll_seconds: float = 1.0,
    stop_event: threading.Event | None = None,
) -> int:
    from immune.adapters.clock.system import SystemClock

    store = JsonScenarioStateStore(state_dir)
    source = DemoDatasetSource(out_root)
    submitter = GatewayEventSubmitter(query_url)
    player = ScenarioPlayer(
        store=store,
        submitter=submitter,
        clock=SystemClock(),
        events_source=source,
        run_rewriter=RunRewriter(),
    )
    stop = stop_event or threading.Event()
    state = store.load(scenario_id) if scenario_id else None
    if state is None and auto_start:
        targets = [scenario_id] if scenario_id else sorted(source.manifests())
        for target in targets:
            if target is None:
                continue
            existing = store.load(target)
            if existing is not None:
                continue
            manifest = source.manifests().get(target)
            if manifest is None:
                raise LookupError(f"scenario {target!r} has not been seeded")
            now = SystemClock().now()
            state = ScenarioState(
                scenario_id=target,
                run_id=(
                    default_run_id
                    if target == scenario_id and default_run_id
                    else str(manifest["run_id"])
                ),
                status=PlayerStatus.RUNNING,
                offset=0,
                speed=1008.0,
                elapsed_seconds=0.0,
                started_at=now,
                updated_at=now,
            )
            store.save(state)
    heartbeat = Path(os.getenv("IMMUNE_HEARTBEAT_DIR", state_dir)) / "simulator.heartbeat"
    anchor_on_complete = os.getenv("IMMUNE_ANCHOR_ON_COMPLETE", "0") == "1"
    anchor_file = Path(os.getenv("IMMUNE_ANCHOR_FILE", str(Path(out_root) / "audit-anchors.jsonl")))
    anchored: set[str] = set()
    while not stop.is_set():
        heartbeat.parent.mkdir(parents=True, exist_ok=True)
        heartbeat.write_text(str(datetime.now(tz=UTC).timestamp()), encoding="utf-8")
        states = [state] if scenario_id and state else list(store.list_states())
        for current in states:
            if current is None or current.status is not PlayerStatus.RUNNING:
                continue
            try:
                player.advance(current.scenario_id)
            except Exception:
                # The state records a safe error code; operators see it in the console.
                failed = store.load(current.scenario_id)
                if failed is not None:
                    store.save(
                        ScenarioState(
                            scenario_id=failed.scenario_id,
                            run_id=failed.run_id,
                            status=PlayerStatus.FAILED,
                            offset=failed.offset,
                            speed=failed.speed,
                            elapsed_seconds=failed.elapsed_seconds,
                            started_at=failed.started_at,
                            updated_at=SystemClock().now(),
                            last_error="submit_failed",
                        )
                    )
        if anchor_on_complete:
            for current in store.list_states():
                if current.status is PlayerStatus.COMPLETED and current.run_id not in anchored:
                    try:
                        _anchor_completed_run(current.run_id, sink_path=anchor_file)
                        anchored.add(current.run_id)
                    except Exception:
                        pass
        stop.wait(poll_seconds)
    return 0


__all__ = [
    "DEFAULT_STATE_DIR",
    "DemoDatasetSource",
    "DemoManifest",
    "JsonScenarioStateStore",
    "play",
    "scenario_catalog",
    "scenario_id_for",
    "seed_scenario",
]
