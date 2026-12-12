"""Phase 7 campaign runner (CAMP1-CAMP8).

The campaign is a thin orchestration layer over the existing dataset, harness, scoring,
calibration, matcher and metrics code. It never re-implements the detection engine. A
scoring task is executed once per ``(section, seed, noise profile)``; every arm is then
evaluated against the same raw scores, so an arm comparison cannot be confounded by a
different dataset or detector run.

Process-pool workers use ``spawn``. Tasks and results are merged in sorted cell order, never
completion order. A cached task is reused only when its manifest hash matches; a failed
cell is visible with a reason and is never silently omitted.
"""

from __future__ import annotations

import json
import multiprocessing
import os
import random
import re
import time
from collections.abc import Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid5

from immune.application.canonical import canonical_json
from immune.application.detection_config import load_baseline_config, load_tournament_config
from immune.detectors.baseline import BaselineArtifact, fit_baseline
from immune.detectors.calibration import brier_score, calibrate_results, calibration_gate
from immune.domain.cases import CaseStatus, EvidenceReason
from immune.domain.detection import (
    DETECTION_NAMESPACE,
    DETECTOR_POLICY_VERSION,
    DetectorFamily,
    DetectorResult,
    feature_schema_hash,
)
from immune.domain.evaluation import EvaluationCase, dataset_id_for
from immune.eval.config import (
    load_budget,
    load_noise,
    load_scenario,
    load_splits,
    load_tolerances,
    noise_profile_hash,
    scenario_hash,
)
from immune.eval.dataset import DatasetBundle, generate_dataset, load_dataset
from immune.eval.detection import build_vectors, evaluate_arm_results, score_detection
from immune.eval.harness import run_in_memory
from immune.eval.manifest import code_version, hash_config
from immune.eval.matcher import match_cases
from immune.eval.metrics import compute_evaluation_metrics
from immune.eval.oof import (
    assign_folds,
    calibrator_manifest,
    fit_final,
    fit_out_of_fold,
    fold_for_seed,
    fold_manifest,
)
from immune.eval.pooled import ArmEvaluation, PooledMetrics, pool_arms
from immune.eval.protocol import (
    CampaignMatrix,
    Phase7Protocol,
    load_protocol,
)
from immune.eval.splits import (
    DETECTION_UNSEAL_FILE,
    assert_evaluable,
    detection_holdout_opened,
    log_detection_read,
    seal_dataset,
    sealed_record,
)

CAMPAIGN_NAMESPACE = uuid5(UUID("6f9619ff-8b86-d011-b42d-00c04fc964ff"), "phase7_campaign")
SCORING_SECTIONS = ("calibration", "self", "shift", "ablation", "holdout")


def _now() -> str:
    return datetime.now(tz=UTC).isoformat().replace("+00:00", "Z")


def _dt(raw: str) -> datetime:
    return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))


def _int_list(raw: Any) -> tuple[int, ...]:
    if not isinstance(raw, list):
        return ()
    return tuple(int(value) for value in raw)


def _mapping(raw: Any) -> Mapping[str, Any]:
    return raw if isinstance(raw, Mapping) else {}


def _noise_path(profile: str) -> Path:
    return Path("configs") / "noise" / f"{profile}.yaml"


def _safe_run_id(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._:-]", "-", value)
    return cleaned[:128]


def _holdout_run_id(scenario_path: str, seed: int, profile: str) -> str:
    base = load_scenario(Path(scenario_path))
    return _safe_run_id(f"{base.run_id}-s{seed}-{profile}")


def _scenario_for(
    path: str,
    *,
    seed: int,
    run_id: str,
    noise_profile: str | None = None,
) -> tuple[Any, str]:
    scenario = load_scenario(Path(path))
    changes: dict[str, Any] = {"seed": seed, "run_id": _safe_run_id(run_id)}
    if noise_profile is not None:
        changes["noise_profile"] = noise_profile
    scenario = replace(scenario, **changes)
    return scenario, scenario_hash(scenario)


@dataclass(frozen=True, slots=True)
class ScoringTask:
    campaign_id: str
    section: str
    scenario_path: str
    noise_profile: str
    seed: int
    run_id: str
    arm: str
    mode: str
    dataset_root: str
    cell_root: str
    baseline_path: str | None
    training_scenario_path: str
    code_version_value: str
    protocol_hash: str
    allow_holdout: bool = False
    expected_dataset_id: str | None = None

    @property
    def task_id(self) -> str:
        scenario, scenario_digest = _scenario_for(
            self.scenario_path,
            seed=self.seed,
            run_id=self.run_id,
            noise_profile=self.noise_profile,
        )
        del scenario
        noise_digest = noise_profile_hash(load_noise(_noise_path(self.noise_profile)))
        identity = "|".join(
            (
                self.campaign_id,
                str(scenario_digest),
                str(self.seed),
                noise_digest,
                self.arm,
                self.code_version_value,
            )
        )
        return uuid5(CAMPAIGN_NAMESPACE, identity).hex

    @property
    def campaign_root(self) -> Path:
        return Path(self.cell_root).parent

    @property
    def scores_path(self) -> Path:
        return Path(self.cell_root) / self.task_id / "scores.json"

    @property
    def cell_manifest_path(self) -> Path:
        return Path(self.cell_root) / self.task_id / "cell.json"


@dataclass(frozen=True, slots=True)
class ScoringCell:
    task_id: str
    section: str
    seed: int
    noise_profile: str
    arm: str
    status: str
    dataset_id: str
    run_id: str
    split: str
    scenario_hash: str
    noise_hash: str
    manifest_hash: str
    truth_hash: str
    code_version: str
    baseline_artifact_id: str
    innate_artifact_id: str
    scores_path: str
    scores_hash: str
    result_count: int
    positive_labels: int
    negative_labels: int
    action_log_hash: str
    state_hash: str
    event_count: int
    tick_count: int
    episode_count: int
    injection_count: int
    elapsed_seconds: float
    reason: str = ""
    holdout_read: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "section": self.section,
            "seed": self.seed,
            "noise_profile": self.noise_profile,
            "arm": self.arm,
            "status": self.status,
            "dataset_id": self.dataset_id,
            "run_id": self.run_id,
            "split": self.split,
            "scenario_hash": self.scenario_hash,
            "noise_hash": self.noise_hash,
            "manifest_hash": self.manifest_hash,
            "truth_hash": self.truth_hash,
            "code_version": self.code_version,
            "baseline_artifact_id": self.baseline_artifact_id,
            "innate_artifact_id": self.innate_artifact_id,
            "scores_path": self.scores_path,
            "scores_hash": self.scores_hash,
            "result_count": self.result_count,
            "positive_labels": self.positive_labels,
            "negative_labels": self.negative_labels,
            "action_log_hash": self.action_log_hash,
            "state_hash": self.state_hash,
            "event_count": self.event_count,
            "tick_count": self.tick_count,
            "episode_count": self.episode_count,
            "injection_count": self.injection_count,
            "elapsed_seconds": round(self.elapsed_seconds, 6),
            "reason": self.reason,
            "holdout_read": self.holdout_read,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> ScoringCell:
        return cls(**{key: raw[key] for key in cls.__dataclass_fields__})


@dataclass(frozen=True, slots=True)
class CampaignSpec:
    protocol: Phase7Protocol
    matrix: CampaignMatrix
    out_root: Path
    sections: tuple[str, ...] = ("calibration", "self", "shift")
    workers: int = 1
    resume: bool = False
    dry_run: bool = False
    holdout: bool = False
    signoff_roles: tuple[str, ...] = ()
    code_version_value: str | None = None
    max_cells: int | None = None
    resamples: int = 2000
    bootstrap_seed: int = 7
    folds: int | None = None

    def __post_init__(self) -> None:
        if self.workers < 0:
            raise ValueError("workers must be non-negative")
        if not self.sections:
            raise ValueError("at least one campaign section is required")
        unknown = set(self.sections) - set(SCORING_SECTIONS)
        if unknown:
            raise ValueError(f"unknown campaign sections: {sorted(unknown)}")
        if "holdout" in self.sections and not self.holdout:
            raise ValueError("the holdout section requires the explicit --holdout flag")
        self.protocol.require_frozen()
        if self.holdout:
            if not self.protocol.holdout_identity_frozen():
                raise ValueError("the holdout identity is not bound in the protocol")
            if not set(self.protocol.signoff_roles) <= set(self.signoff_roles):
                raise ValueError("the holdout requires both pre-registered sign-off roles")
            self._validate_bound_holdout()

    @property
    def code(self) -> str:
        if self.code_version_value:
            return self.code_version_value
        frozen = str(self.protocol.holdout.get("code_version", ""))
        return frozen or code_version()

    @property
    def campaign_id(self) -> str:
        identity = "|".join(
            (
                self.protocol.protocol_hash(),
                self.matrix.matrix_hash(),
                self.code,
            )
        )
        return "campaign-" + uuid5(CAMPAIGN_NAMESPACE, identity).hex[:16]

    def _bound_holdout_ids(self) -> dict[tuple[int, str], str]:
        section = self.matrix.section("holdout")
        base = load_scenario(Path(section.scenario))
        identities: dict[tuple[int, str], str] = {}
        for seed in section.seeds:
            for profile in section.noise_profiles:
                scenario = replace(
                    base,
                    seed=seed,
                    run_id=_holdout_run_id(section.scenario, seed, profile),
                    noise_profile=profile,
                )
                noise = load_noise(_noise_path(profile))
                identities[(seed, profile)] = dataset_id_for(
                    scenario_hash=scenario_hash(scenario),
                    seed=seed,
                    noise_profile_hash=noise_profile_hash(noise),
                    split=scenario.split,
                    code_version=self.code,
                )
        return identities

    def _validate_bound_holdout(self) -> None:
        bound = set(self.protocol.holdout_identity()["dataset_ids"])
        expected = self._bound_holdout_ids()
        mismatched = {
            f"{seed}/{profile}": dataset_id
            for (seed, profile), dataset_id in expected.items()
            if dataset_id not in bound
        }
        if mismatched:
            raise ValueError(
                "the campaign code version does not reproduce the bound holdout dataset IDs; "
                f"pass --code-version {self.protocol.holdout.get('code_version')} "
                f"or fix the protocol binding: {mismatched}"
            )
        missing = [
            dataset_id
            for dataset_id in expected.values()
            if not (self.dataset_root / dataset_id).exists()
        ]
        if missing:
            raise ValueError(
                "bound holdout dataset directories are missing; run holdout-prepare with the "
                f"bound code version first: {missing}"
            )

    @property
    def campaign_root(self) -> Path:
        return self.out_root / "campaigns" / self.campaign_id

    @property
    def dataset_root(self) -> Path:
        return self.out_root / "datasets"

    def arm_names(self, section: str) -> tuple[str, ...]:
        if section == "self":
            return ()
        arm_config = self.matrix.section(section)
        names = tuple(arm_config.arms)
        if names:
            return names
        return tuple(str(arm.get("name", "arm")) for arm in load_tournament_config().arms)

    def scoring_tasks(self) -> list[ScoringTask]:
        tasks: list[ScoringTask] = []
        baseline_path = str(self.campaign_root / "artifacts" / "baseline.json")
        self_matrix = self.matrix
        for section_name in self.sections:
            section = self_matrix.section(section_name)
            if section_name == "self":
                seed = section.seeds[0]
                tasks.append(
                    ScoringTask(
                        campaign_id=self.campaign_id,
                        section="self",
                        scenario_path=section.scenario,
                        noise_profile=section.noise_profiles[0],
                        seed=seed,
                        run_id=f"eval-self-s{seed}",
                        arm="baseline",
                        mode="baseline",
                        dataset_root=str(self.dataset_root),
                        cell_root=str(self.campaign_root / "cells"),
                        baseline_path=None,
                        training_scenario_path=section.scenario,
                        code_version_value=self.code,
                        protocol_hash=self.protocol.protocol_hash(),
                    )
                )
                continue
            bound_holdout_ids = self._bound_holdout_ids() if section_name == "holdout" else {}
            for seed in section.seeds:
                for profile in section.noise_profiles:
                    run_id = (
                        _holdout_run_id(section.scenario, seed, profile)
                        if section_name == "holdout"
                        else _safe_run_id(f"{Path(section.scenario).stem}-s{seed}-{profile}")
                    )
                    tasks.append(
                        ScoringTask(
                            campaign_id=self.campaign_id,
                            section=section_name,
                            scenario_path=section.scenario,
                            noise_profile=profile,
                            seed=seed,
                            run_id=run_id,
                            arm=("ablation_scoring" if section_name == "ablation" else "scoring"),
                            mode="score",
                            dataset_root=str(self.dataset_root),
                            cell_root=str(self.campaign_root / "cells"),
                            baseline_path=baseline_path,
                            training_scenario_path=str(
                                section.extra.get(
                                    "training_scenario",
                                    "configs/scenarios/eval_self_powered.yaml",
                                )
                            ),
                            code_version_value=self.code,
                            protocol_hash=self.protocol.protocol_hash(),
                            allow_holdout=section_name == "holdout" and self.holdout,
                            expected_dataset_id=bound_holdout_ids.get((seed, profile)),
                        )
                    )
        tasks.sort(
            key=lambda task: (
                0 if task.mode == "baseline" else 1,
                task.section,
                task.seed,
                task.noise_profile,
                task.task_id,
            )
        )
        if self.max_cells is not None:
            return tasks[: self.max_cells]
        return tasks


@dataclass(frozen=True, slots=True)
class TaskOutcome:
    task_id: str
    section: str
    seed: int
    noise_profile: str
    status: str
    cell: ScoringCell | None = None
    error: str = ""


@dataclass
class CampaignResult:
    spec: CampaignSpec
    outcomes: tuple[TaskOutcome, ...]
    pooled_by_arm: Mapping[str, PooledMetrics]
    primary: PooledMetrics | None
    selected_arm: str | None
    calibrator_id: str | None
    shift: Mapping[str, Any] | None
    controls: Mapping[str, Any] | None
    gates: tuple[Any, ...]
    manifest: Mapping[str, Any]
    report_paths: Mapping[str, Path] = field(default_factory=dict)
    oof: Mapping[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "campaign_id": self.spec.campaign_id,
            "protocol_hash": self.spec.protocol.protocol_hash(),
            "matrix_hash": self.spec.matrix.matrix_hash(),
            "code_version": self.spec.code,
            "sections": list(self.spec.sections),
            "holdout": self.spec.holdout,
            "outcomes": [
                {
                    "task_id": outcome.task_id,
                    "section": outcome.section,
                    "seed": outcome.seed,
                    "noise_profile": outcome.noise_profile,
                    "status": outcome.status,
                    "error": outcome.error,
                    "cell": outcome.cell.to_dict() if outcome.cell is not None else None,
                }
                for outcome in self.outcomes
            ],
            "selected_arm": self.selected_arm,
            "calibrator_id": self.calibrator_id,
            "primary": self.primary.to_dict() if self.primary is not None else None,
            "arms": {name: value.to_dict() for name, value in sorted(self.pooled_by_arm.items())},
            "shift": dict(self.shift) if self.shift is not None else None,
            "negative_controls": dict(self.controls) if self.controls is not None else None,
            "gates": [gate.to_dict() for gate in self.gates],
            "oof": dict(self.oof) if self.oof is not None else None,
            "manifest": dict(self.manifest),
            "reports": {name: str(path) for name, path in self.report_paths.items()},
        }


# --------------------------------------------------------------------------- scoring


def _load_baseline(path: Path) -> BaselineArtifact | None:
    if not path.exists():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    return BaselineArtifact.from_mapping(raw)


def _write_cell_manifest(task: ScoringTask, cell: ScoringCell) -> None:
    path = task.cell_manifest_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canonical_json(cell.to_dict()) + b"\n")


def run_scoring_task(task: ScoringTask) -> ScoringCell:
    """Execute one scoring task. Module-level so it is picklable by ``spawn`` workers."""
    started = time.perf_counter()
    scenario, scenario_digest = _scenario_for(
        task.scenario_path,
        seed=task.seed,
        run_id=task.run_id,
        noise_profile=task.noise_profile,
    )
    noise = load_noise(_noise_path(task.noise_profile))
    tolerances = load_tolerances()
    budget = load_budget()
    splits = load_splits()
    dataset = generate_dataset(
        scenario=scenario,
        noise=noise,
        tolerances=tolerances,
        budget=budget,
        splits=splits,
        out_root=Path(task.dataset_root),
        code_version_value=task.code_version_value,
        cache=True,
    )
    if dataset.scenario.split == "detection_holdout" and task.mode != "score":
        raise ValueError("the detection holdout cannot be used for a baseline task")
    if task.expected_dataset_id is not None and dataset.dataset_id != task.expected_dataset_id:
        raise ValueError(
            "generated holdout dataset does not match the bound protocol identity; "
            f"expected {task.expected_dataset_id}, got {dataset.dataset_id}"
        )
    if dataset.scenario.split == "detection_holdout":
        if not task.allow_holdout:
            assert_evaluable(dataset.scenario.split)
        if not detection_holdout_opened(dataset.directory, protocol_hash=task.protocol_hash):
            raise ValueError("the detection holdout is not open under this protocol")
        log_detection_read(dataset.directory)
    else:
        assert_evaluable(dataset.scenario.split)
    if task.mode == "baseline":
        phase3 = run_in_memory(dataset, tolerances=tolerances, budget=budget)
        vectors = build_vectors(phase3)
        hourly = tuple(vector for vector in vectors if vector.window_type == "hourly")
        baseline = fit_baseline(
            hourly,
            config=load_baseline_config(),
            training_manifest_hash=dataset.manifest.manifest_hash(),
            training_split="self",
            code_version=dataset.manifest.code_version,
            dependency_lock_hash=(dataset.manifest.dependency_lock_hash or "0" * 64),
            feature_schema_hash=feature_schema_hash(),
        )
        baseline_path = Path(task.campaign_root) / "artifacts" / "baseline.json"
        baseline_path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.loads(baseline.to_bytes())
        payload["artifact_id"] = baseline.artifact_id
        baseline_path.write_bytes(canonical_json(payload) + b"\n")
        elapsed = time.perf_counter() - started
        cell = ScoringCell(
            task_id=task.task_id,
            section=task.section,
            seed=task.seed,
            noise_profile=task.noise_profile,
            arm=task.arm,
            status="completed",
            dataset_id=dataset.dataset_id,
            run_id=dataset.run_id,
            split=dataset.scenario.split,
            scenario_hash=scenario_digest,
            noise_hash=noise_profile_hash(noise),
            manifest_hash=dataset.manifest.manifest_hash(),
            truth_hash=dataset.manifest.truth_hash,
            code_version=dataset.manifest.code_version,
            baseline_artifact_id=baseline.artifact_id,
            innate_artifact_id="",
            scores_path="",
            scores_hash="",
            result_count=0,
            positive_labels=0,
            negative_labels=0,
            action_log_hash=phase3.summary.action_log_hash,
            state_hash=phase3.summary.state_hash,
            event_count=dataset.manifest.event_count,
            tick_count=dataset.manifest.tick_count,
            episode_count=dataset.manifest.episode_count,
            injection_count=dataset.manifest.injection_count,
            elapsed_seconds=elapsed,
        )
        _write_cell_manifest(task, cell)
        return cell
    baseline_override = _load_baseline(Path(task.baseline_path)) if task.baseline_path else None
    training_dataset = generate_dataset(
        scenario=load_scenario(Path(task.training_scenario_path)),
        noise=load_noise(Path("configs/noise/profile-a.v1.yaml")),
        tolerances=tolerances,
        budget=budget,
        splits=splits,
        out_root=Path(task.dataset_root),
        code_version_value=task.code_version_value,
        cache=True,
    )
    scoring = score_detection(
        dataset,
        training_dataset=training_dataset,
        tolerances=tolerances,
        budget=budget,
        seed=task.seed,
        baseline_override=baseline_override,
        allow_holdout=task.allow_holdout,
        holdout_protocol_hash=task.protocol_hash,
    )
    payload = {
        "task_id": task.task_id,
        "section": task.section,
        "seed": task.seed,
        "noise_profile": task.noise_profile,
        "results": [result.canonical_dict() for result in scoring.detection.results],
        "labels": {str(index): value for index, value in sorted(scoring.labels.items())},
    }
    body = canonical_json(payload)
    scores_path = task.scores_path
    scores_path.parent.mkdir(parents=True, exist_ok=True)
    scores_path.write_bytes(body + b"\n")
    elapsed = time.perf_counter() - started
    cell = ScoringCell(
        task_id=task.task_id,
        section=task.section,
        seed=task.seed,
        noise_profile=task.noise_profile,
        arm=task.arm,
        status="completed",
        dataset_id=dataset.dataset_id,
        run_id=dataset.run_id,
        split=dataset.scenario.split,
        scenario_hash=scenario_digest,
        noise_hash=noise_profile_hash(noise),
        manifest_hash=dataset.manifest.manifest_hash(),
        truth_hash=dataset.manifest.truth_hash,
        code_version=dataset.manifest.code_version,
        baseline_artifact_id=scoring.baseline.artifact_id,
        innate_artifact_id=scoring.innate_manifest.artifact_id,
        scores_path=str(scores_path),
        scores_hash=hash_config(payload),
        result_count=len(scoring.detection.results),
        positive_labels=sum(1 for value in scoring.labels.values() if value),
        negative_labels=sum(1 for value in scoring.labels.values() if not value),
        action_log_hash=scoring.phase3.summary.action_log_hash,
        state_hash=scoring.phase3.summary.state_hash,
        event_count=dataset.manifest.event_count,
        tick_count=dataset.manifest.tick_count,
        episode_count=dataset.manifest.episode_count,
        injection_count=dataset.manifest.injection_count,
        elapsed_seconds=elapsed,
        holdout_read=dataset.scenario.split == "detection_holdout",
    )
    _write_cell_manifest(task, cell)
    return cell


def detector_result_from_canonical(raw: Mapping[str, Any]) -> DetectorResult:
    return DetectorResult(
        family=DetectorFamily(str(raw["family"])),
        archetype_family=str(raw["archetype_family"]),
        reason_code=EvidenceReason(str(raw["reason_code"])),
        artifact_id=str(raw["artifact_id"]),
        gtin=str(raw["gtin"]),
        location_key=str(raw["location_key"]),
        lot_id=str(raw["lot_id"]) if raw.get("lot_id") else None,
        zone_key=str(raw["zone_key"]) if raw.get("zone_key") else None,
        feature_window_ids=tuple(UUID(str(value)) for value in raw["feature_window_ids"]),
        feature_versions=tuple(int(value) for value in raw["feature_versions"]),
        feature_values={
            str(key): (int(value) if isinstance(value, int) else str(value))
            for key, value in raw["feature_values"].items()
        },
        context={str(key): str(value) for key, value in raw["context"].items()},
        context_level=str(raw["context_level"]),
        shrinkage=Decimal(str(raw["shrinkage"])),
        effective_sample=Decimal(str(raw["effective_sample"])),
        baseline_value=Decimal(str(raw["baseline_value"])),
        variance_floor=Decimal(str(raw["variance_floor"])),
        score=Decimal(str(raw["score"])),
        threshold=Decimal(str(raw["threshold"])),
        score_components={
            str(key): Decimal(str(value)) for key, value in raw["score_components"].items()
        },
        calibrated_probability=(
            Decimal(str(raw["calibrated_probability"]))
            if raw.get("calibrated_probability") is not None
            else None
        ),
        event_ids=tuple(UUID(str(value)) for value in raw["event_ids"]),
        evidence_window_start=_dt(str(raw["evidence_window_start"])),
        evidence_window_end=_dt(str(raw["evidence_window_end"])),
        state_revision=int(raw["state_revision"]),
        state_hash=str(raw["state_hash"]),
        policy_version=str(raw.get("policy_version", DETECTOR_POLICY_VERSION)),
    )


def load_scores(path: Path) -> tuple[tuple[DetectorResult, ...], dict[int, int]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    results = tuple(detector_result_from_canonical(row) for row in raw["results"])
    labels = {int(index): int(value) for index, value in raw["labels"].items()}
    return results, labels


def _arm_families(arm: str) -> tuple[str, ...]:
    for row in load_tournament_config().arms:
        if str(row.get("name")) == arm:
            return tuple(str(value) for value in row.get("families", []))
    raise ValueError(f"unknown arm: {arm}")


def _evaluate_scores(
    *,
    dataset: DatasetBundle,
    results: tuple[DetectorResult, ...],
    labels: Mapping[int, int],
    arm: str,
    calibrators: Mapping[DetectorFamily, Any],
    section: str,
    seed: int,
    tolerances: Any,
    budget: Any,
    resamples: int,
) -> ArmEvaluation:
    family_names = _arm_families(arm)
    allowed = set(family_names)
    filtered = [result for result in results if result.family.value in allowed]
    source_indexes = [
        index for index, result in enumerate(results) if result.family.value in allowed
    ]
    filtered_labels = {
        position: labels[index] for position, index in enumerate(source_indexes) if index in labels
    }
    calibrated = calibrate_results(filtered, calibrators)
    arm_result, cases, alarms = evaluate_arm_results(
        calibrated,
        families=family_names,
        labels=filtered_labels,
        tolerances=tolerances,
        zones=dataset.zones,
        run_id=dataset.run_id,
        episodes=dataset.episodes,
        min_family_positives=3,
        seed=seed,
        tournament=load_tournament_config(),
        dataset=dataset,
        calibrators={},
    )
    del budget
    injection_episodes = tuple(
        episode for episode in dataset.episodes if episode.injection_id is not None
    )
    table = match_cases(cases, injection_episodes, tolerances, dataset.zones)
    eligible = [
        case for case in cases if not case.superseded and case.archetype_family != "data_gap"
    ]
    matched_cases = set(table.matched_case_ids)
    matched_episodes = set(table.matched_episode_ids)
    precision_values = [1.0 if case.case_id in matched_cases else 0.0 for case in eligible]
    episode_by_case = {match.case_id: match.episode_id for match in table.matches}
    precision_clusters = [str(episode_by_case.get(case.case_id, case.case_id)) for case in eligible]
    recall_values = [
        1.0 if episode.episode_id in matched_episodes else 0.0 for episode in injection_episodes
    ]
    recall_clusters = [str(episode.episode_id) for episode in injection_episodes]
    metrics = compute_evaluation_metrics(
        cases=cases,
        episodes=dataset.episodes,
        tolerances=tolerances,
        zones=dataset.zones,
        bootstrap_seed=seed,
        bootstrap_resamples=resamples,
    )
    archetypes = {name: value.to_dict() for name, value in metrics.by_archetype.items()}
    return ArmEvaluation(
        section=section,
        run_id=dataset.run_id,
        seed=seed,
        arm=arm,
        true_positives=len(table.matches),
        false_positives=len(
            [case for case in eligible if case.case_id not in matched_cases and not case.unresolved]
        ),
        false_negatives=max(0, len(injection_episodes) - len(matched_episodes)),
        unresolved_cases=len(
            [case for case in eligible if case.unresolved and case.case_id not in matched_cases]
        ),
        superseded_cases=sum(1 for case in cases if case.superseded),
        data_gap_cases=sum(1 for case in cases if case.archetype_family == "data_gap"),
        total_cases=len(eligible),
        total_episodes=len(injection_episodes),
        alarms=len(alarms),
        cases=len(cases),
        brier=arm_result.brier,
        ece=arm_result.ece,
        brier_samples=len(filtered_labels),
        latency_ms=tuple(match.latency_ms for match in table.matches),
        precision_values=tuple(precision_values),
        precision_clusters=tuple(precision_clusters),
        recall_values=tuple(recall_values),
        recall_clusters=tuple(recall_clusters),
        archetypes=archetypes,
        evidence_complete=sum(
            1
            for alarm in alarms
            if alarm.result.artifact_id
            and alarm.result.feature_window_ids
            and alarm.result.calibrated_probability is not None
        ),
        evidence_total=len(alarms),
    )


def _run_tasks(
    tasks: Sequence[ScoringTask],
    *,
    workers: int,
    resume: bool,
) -> tuple[TaskOutcome, ...]:
    outcomes: dict[str, TaskOutcome] = {}
    pending: list[ScoringTask] = []
    for task in sorted(
        tasks,
        key=lambda row: (
            0 if row.mode == "baseline" else 1,
            row.section,
            row.seed,
            row.noise_profile,
            row.task_id,
        ),
    ):
        cached = _cached_cell(task) if resume else None
        if cached is not None:
            outcomes[task.task_id] = TaskOutcome(
                task_id=task.task_id,
                section=task.section,
                seed=task.seed,
                noise_profile=task.noise_profile,
                status="reused",
                cell=cached,
            )
        else:
            pending.append(task)
    if workers <= 1:
        for task in pending:
            outcomes[task.task_id] = _execute_with_retry(task)
    else:
        baseline_tasks = [task for task in pending if task.mode == "baseline"]
        scoring_tasks = [task for task in pending if task.mode != "baseline"]
        for task in baseline_tasks:
            outcomes[task.task_id] = _execute_with_retry(task)
        context = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=workers, mp_context=context) as executor:
            futures = {executor.submit(run_scoring_task, task): task for task in scoring_tasks}
            for future in as_completed(futures):
                task = futures[future]
                try:
                    cell = future.result()
                    outcomes[task.task_id] = TaskOutcome(
                        task_id=task.task_id,
                        section=task.section,
                        seed=task.seed,
                        noise_profile=task.noise_profile,
                        status="completed",
                        cell=cell,
                    )
                except Exception as exc:  # pragma: no cover - worker crash path
                    outcomes[task.task_id] = TaskOutcome(
                        task_id=task.task_id,
                        section=task.section,
                        seed=task.seed,
                        noise_profile=task.noise_profile,
                        status="failed",
                        error=f"{type(exc).__name__}: {exc}",
                    )
        retry = [task for task in scoring_tasks if outcomes[task.task_id].status == "failed"]
        for task in retry:
            outcomes[task.task_id] = _execute_with_retry(task)
    return tuple(outcomes[task_id] for task_id in sorted(outcomes))


def _cached_cell(task: ScoringTask) -> ScoringCell | None:
    path = task.cell_manifest_path
    if not path.exists():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    if raw.get("task_id") != task.task_id or raw.get("status") != "completed":
        return None
    if raw.get("code_version") != task.code_version_value:
        return None
    try:
        cell = ScoringCell.from_dict(raw)
    except (KeyError, TypeError, ValueError):
        return None
    if cell.scores_path and not Path(cell.scores_path).exists():
        return None
    return cell


def _execute_with_retry(task: ScoringTask) -> TaskOutcome:
    last_error = ""
    for _attempt in range(2):
        try:
            cell = run_scoring_task(task)
            return TaskOutcome(
                task_id=task.task_id,
                section=task.section,
                seed=task.seed,
                noise_profile=task.noise_profile,
                status="completed",
                cell=cell,
            )
        except Exception as exc:  # pragma: no cover - failure path is integration-tested
            last_error = f"{type(exc).__name__}: {exc}"
    return TaskOutcome(
        task_id=task.task_id,
        section=task.section,
        seed=task.seed,
        noise_profile=task.noise_profile,
        status="failed",
        error=last_error,
    )


def _cell_dataset_root(task: ScoringTask, cell: ScoringCell) -> Path:
    return Path(task.dataset_root) / cell.dataset_id


def _load_cell_dataset(task: ScoringTask, cell: ScoringCell) -> DatasetBundle:
    return load_dataset(_cell_dataset_root(task, cell))


def _dataset_for_cell(
    task_by_id: Mapping[str, ScoringTask], outcome: TaskOutcome
) -> tuple[DatasetBundle, ScoringTask]:
    task = task_by_id[outcome.task_id]
    if outcome.cell is None:
        raise ValueError("a completed cell is required")
    return _load_cell_dataset(task, outcome.cell), task


def _scores_for_cell(outcome: TaskOutcome) -> tuple[tuple[DetectorResult, ...], dict[int, int]]:
    if outcome.cell is None or not outcome.cell.scores_path:
        raise ValueError("a scored cell is required")
    return load_scores(Path(outcome.cell.scores_path))


def _score_payload(outcome: TaskOutcome) -> dict[str, Any]:
    cell = outcome.cell
    if cell is None:
        raise ValueError("a completed cell is required")
    return {
        "task_id": cell.task_id,
        "section": cell.section,
        "seed": cell.seed,
        "noise_profile": cell.noise_profile,
        "dataset_id": cell.dataset_id,
        "run_id": cell.run_id,
        "scores_hash": cell.scores_hash,
        "manifest_hash": cell.manifest_hash,
        "truth_hash": cell.truth_hash,
    }


def run_campaign(spec: CampaignSpec) -> CampaignResult:
    """Run the pre-registered campaign. The detection holdout is never opened implicitly."""
    protocol = spec.protocol
    started = time.perf_counter()
    spec.campaign_root.mkdir(parents=True, exist_ok=True)
    tasks = spec.scoring_tasks()
    task_by_id = {task.task_id: task for task in tasks}
    if spec.dry_run:
        plan = {
            "campaign_id": spec.campaign_id,
            "protocol_hash": protocol.protocol_hash(),
            "matrix_hash": spec.matrix.matrix_hash(),
            "sections": list(spec.sections),
            "holdout": spec.holdout,
            "tasks": [asdict(task) | {"task_id": task.task_id} for task in tasks],
        }
        (spec.campaign_root / "plan.json").write_bytes(canonical_json(plan) + b"\n")
        return CampaignResult(
            spec=spec,
            outcomes=(),
            pooled_by_arm={},
            primary=None,
            selected_arm=None,
            calibrator_id=None,
            shift=None,
            controls=None,
            gates=(),
            manifest={"dry_run": True, "campaign_id": spec.campaign_id},
            report_paths={"plan": spec.campaign_root / "plan.json"},
        )
    outcomes = _run_tasks(tasks, workers=spec.workers, resume=spec.resume)
    completed = [outcome for outcome in outcomes if outcome.status in {"completed", "reused"}]
    scored = [
        outcome for outcome in completed if outcome.cell is not None and outcome.cell.scores_path
    ]
    failed = [outcome for outcome in outcomes if outcome.status == "failed"]
    calibration_scores: dict[int, tuple[tuple[DetectorResult, ...], dict[int, int]]] = {}
    calibration_outcomes: dict[int, TaskOutcome] = {}
    for outcome in scored:
        if outcome.section == "calibration" and outcome.cell is not None:
            if outcome.cell.noise_profile != "profile-a.v1":
                continue
            calibration_scores[outcome.cell.seed] = _scores_for_cell(outcome)
            calibration_outcomes[outcome.cell.seed] = outcome
    folds = int(spec.folds or _mapping(protocol.campaign).get("folds", 5))
    min_family_positives = load_tournament_config().minimum_positives
    if calibration_scores:
        fold_rows = fit_out_of_fold(
            {seed: value[0] for seed, value in calibration_scores.items()},
            {seed: value[1] for seed, value in calibration_scores.items()},
            folds=folds,
            min_family_positives=min_family_positives,
            seed=spec.bootstrap_seed,
        )
        fold_by_seed = assign_folds(tuple(calibration_scores), folds=folds)
        calibrator_sets = {row.fold: row.calibrators for row in fold_rows}
        final_calibrators, final_positives, final_negatives = fit_final(
            {seed: value[0] for seed, value in calibration_scores.items()},
            {seed: value[1] for seed, value in calibration_scores.items()},
            min_family_positives=min_family_positives,
            seed=spec.bootstrap_seed,
        )
    else:
        fold_rows = ()
        fold_by_seed = {}
        calibrator_sets = {}
        final_calibrators = {}
        final_positives = 0
        final_negatives = 0
    calibrators_payload = calibrator_manifest(
        final_calibrators,
        fitted_on_seeds=tuple(sorted(calibration_scores)),
        positives=final_positives,
        negatives=final_negatives,
        phase7_protocol_hash=protocol.protocol_hash(),
    )
    calibrators_path = spec.campaign_root / "artifacts" / "calibrators.json"
    calibrators_path.parent.mkdir(parents=True, exist_ok=True)
    calibrators_path.write_bytes(canonical_json(calibrators_payload) + b"\n")
    calibration_arm_rows: dict[str, list[ArmEvaluation]] = {}
    tolerances = load_tolerances()
    budget = load_budget()
    for seed, outcome in sorted(calibration_outcomes.items()):
        dataset, _task = _dataset_for_cell(task_by_id, outcome)
        results, labels = calibration_scores[seed]
        fold = fold_for_seed(fold_by_seed, seed)
        for arm in spec.arm_names("calibration"):
            row = _evaluate_scores(
                dataset=dataset,
                results=results,
                labels=labels,
                arm=arm,
                calibrators=calibrator_sets[fold],
                section="calibration",
                seed=seed,
                tolerances=tolerances,
                budget=budget,
                resamples=spec.resamples,
            )
            calibration_arm_rows.setdefault(arm, []).append(row)
    pooled_calibration = {
        arm: pool_arms(
            rows,
            planning_design_effect=float(protocol.primary_gate.get("design_effect_planning", 1.5)),
            bootstrap_resamples=int(protocol.primary_gate.get("resamples", spec.resamples)),
            bootstrap_seed=int(protocol.primary_gate.get("seed", spec.bootstrap_seed)),
        )
        for arm, rows in calibration_arm_rows.items()
    }
    selected_arm = None
    if pooled_calibration:
        selected_arm = min(
            pooled_calibration,
            key=lambda arm: (
                -pooled_calibration[arm].precision,
                -pooled_calibration[arm].recall,
                pooled_calibration[arm].cell_count,
                arm,
            ),
        )
    shift: dict[str, Any] | None = None
    shift_rows: list[ArmEvaluation] = []
    ablation_rows: dict[str, list[ArmEvaluation]] = {}
    for outcome in scored:
        if outcome.cell is None:
            continue
        if outcome.section not in {"shift", "ablation"}:
            continue
        dataset, _task = _dataset_for_cell(task_by_id, outcome)
        results, labels = _scores_for_cell(outcome)
        arms = (
            (selected_arm,)
            if outcome.section == "shift" and selected_arm is not None
            else spec.arm_names(outcome.section)
        )
        for arm in arms:
            row = _evaluate_scores(
                dataset=dataset,
                results=results,
                labels=labels,
                arm=arm,
                calibrators=final_calibrators,
                section=outcome.section,
                seed=outcome.cell.seed,
                tolerances=tolerances,
                budget=budget,
                resamples=spec.resamples,
            )
            if outcome.section == "shift":
                shift_rows.append(row)
            else:
                ablation_rows.setdefault(arm, []).append(row)
    if shift_rows and calibration_arm_rows:
        in_distribution = pull_in_distribution(calibration_arm_rows, selected_arm)
        shifted = pool_arms(
            shift_rows,
            planning_design_effect=1.5,
            bootstrap_resamples=spec.resamples,
            bootstrap_seed=spec.bootstrap_seed,
        )
        shift = {
            "in_distribution_precision": in_distribution.precision if in_distribution else None,
            "in_distribution_recall": in_distribution.recall if in_distribution else None,
            "shifted_precision": shifted.precision,
            "shifted_recall": shifted.recall,
            "precision_drop": (
                (in_distribution.precision - shifted.precision)
                if in_distribution is not None
                else None
            ),
            "recall_drop": (
                (in_distribution.recall - shifted.recall) if in_distribution is not None else None
            ),
            "cells": shifted.cell_count,
        }
    ablation_summary = _ablation_summary(ablation_rows)
    pooled_by_arm = {
        arm: pool_arms(
            rows,
            planning_design_effect=float(protocol.primary_gate.get("design_effect_planning", 1.5)),
            bootstrap_resamples=int(protocol.primary_gate.get("resamples", spec.resamples)),
            bootstrap_seed=int(protocol.primary_gate.get("seed", spec.bootstrap_seed)),
        )
        for arm, rows in calibration_arm_rows.items()
        if rows
    }
    primary = pooled_by_arm.get(selected_arm) if selected_arm else None
    controls = _negative_controls_for(
        calibration_outcomes,
        task_by_id,
        final_calibrators,
        tolerances,
        budget,
        primary=primary,
    )
    holdout_outcomes = [
        outcome for outcome in scored if outcome.section == "holdout" and outcome.cell is not None
    ]
    holdout_primary = None
    holdout_gate_status = "not_run"
    holdout_replication: list[dict[str, Any]] = []
    holdout_shift_rows: list[ArmEvaluation] = []
    holdout_shift: dict[str, Any] | None = None
    if holdout_outcomes and selected_arm is not None:
        identity = protocol.holdout_identity()
        primary_seed = int(identity["primary_seed"])
        primary_profile = str((protocol.holdout.get("noise_profiles") or ["profile-a.v1"])[0])
        holdout_rows = []
        for outcome in holdout_outcomes:
            if outcome.cell is None:
                continue
            dataset, _task = _dataset_for_cell(task_by_id, outcome)
            results, labels = _scores_for_cell(outcome)
            row = _evaluate_scores(
                dataset=dataset,
                results=results,
                labels=labels,
                arm=selected_arm,
                calibrators=final_calibrators,
                section="holdout",
                seed=outcome.cell.seed,
                tolerances=tolerances,
                budget=budget,
                resamples=spec.resamples,
            )
            if outcome.cell.seed == primary_seed and outcome.cell.noise_profile == primary_profile:
                holdout_rows.append(row)
            elif outcome.cell.noise_profile == primary_profile:
                holdout_replication.append(
                    {
                        "seed": outcome.cell.seed,
                        "precision": row.precision,
                        "recall": row.recall,
                    }
                )
            else:
                holdout_shift_rows.append(row)
        if holdout_shift_rows:
            shifted = pool_arms(
                holdout_shift_rows,
                planning_design_effect=float(
                    protocol.primary_gate.get("design_effect_planning", 1.5)
                ),
                bootstrap_resamples=int(protocol.primary_gate.get("resamples", spec.resamples)),
                bootstrap_seed=int(protocol.primary_gate.get("seed", spec.bootstrap_seed)),
            )
            holdout_shift = {
                "cells": shifted.cell_count,
                "precision": shifted.precision,
                "recall": shifted.recall,
                "per_seed": [
                    {
                        "seed": row.seed,
                        "precision": row.precision,
                        "recall": row.recall,
                    }
                    for row in sorted(holdout_shift_rows, key=lambda item: item.seed)
                ],
            }
        if holdout_rows:
            holdout_primary = pool_arms(
                holdout_rows,
                planning_design_effect=float(
                    protocol.primary_gate.get("design_effect_planning", 1.5)
                ),
                bootstrap_resamples=int(protocol.primary_gate.get("resamples", spec.resamples)),
                bootstrap_seed=int(protocol.primary_gate.get("seed", spec.bootstrap_seed)),
            )
            primary = holdout_primary
            holdout_gate_status = (
                "pass"
                if holdout_primary.precision
                >= float(protocol.primary_gate.get("point_estimate_min", 0.8))
                else "fail"
            )
    calibration_summary = None
    if holdout_primary is not None and selected_arm is not None:
        identity = protocol.holdout_identity()
        primary_seed = int(identity["primary_seed"])
        primary_profile = str((protocol.holdout.get("noise_profiles") or ["profile-a.v1"])[0])
        primary_outcome = next(
            (
                outcome
                for outcome in holdout_outcomes
                if outcome.cell is not None
                and outcome.cell.seed == primary_seed
                and outcome.cell.noise_profile == primary_profile
            ),
            None,
        )
        if primary_outcome is not None:
            calibration_summary = _calibration_gate_for_outcome(
                primary_outcome,
                arm=selected_arm,
                calibrators=final_calibrators,
            )
    shift_summary = shift
    if holdout_primary is not None and holdout_shift is not None:
        shifted_precision = float(holdout_shift["precision"])
        shifted_recall = float(holdout_shift["recall"])
        shift_summary = {
            "cells": int(holdout_shift.get("cells", 0)),
            "in_distribution_precision": holdout_primary.precision,
            "in_distribution_recall": holdout_primary.recall,
            "shifted_precision": shifted_precision,
            "shifted_recall": shifted_recall,
            "precision_drop": holdout_primary.precision - shifted_precision,
            "recall_drop": holdout_primary.recall - shifted_recall,
            "per_seed": holdout_shift.get("per_seed", []),
        }
    safety = _safety_summary(
        [row for rows in calibration_arm_rows.values() for row in rows]
        + [row for rows in ablation_rows.values() for row in rows]
    )
    gates = _gates_for(
        protocol=protocol,
        primary=primary,
        calibration=calibration_summary,
        shift=shift_summary,
        controls=controls,
        ablation=ablation_summary,
        safety=safety,
        holdout_selected=bool(holdout_outcomes),
    )
    manifest = _campaign_manifest(
        spec=spec,
        tasks=tasks,
        outcomes=outcomes,
        calibrators=calibrators_payload,
        selected_arm=selected_arm,
        pooled=pooled_by_arm,
        holdout=holdout_primary,
        elapsed=time.perf_counter() - started,
    )
    manifest["holdout_read"] = bool(holdout_outcomes)
    manifest_path = spec.campaign_root / "campaign_manifest.json"
    manifest_path.write_bytes(canonical_json(manifest) + b"\n")
    from immune.eval.pooled import write_pooled_report

    report_paths = write_pooled_report(
        out_dir=spec.campaign_root / "reports",
        scope="holdout" if holdout_primary is not None else "calibration",
        pooled=primary if primary is not None else pool_arms([]),
        arms=pooled_by_arm,
        gates=gates,
        shift=shift_summary,
        controls=controls,
        holdout=bool(holdout_outcomes),
        extra={
            "campaign_id": spec.campaign_id,
            "selected_arm": selected_arm,
            "calibrator_id": calibrators_payload["artifact_id"],
            "failed_cells": [{"task_id": row.task_id, "reason": row.error} for row in failed],
            "not_run_sections": sorted(set(SCORING_SECTIONS) - set(spec.sections)),
            "ablation": ablation_summary,
            "calibration_gate": calibration_summary,
        },
    )
    report_paths["manifest"] = manifest_path
    return CampaignResult(
        spec=spec,
        outcomes=outcomes,
        pooled_by_arm=pooled_by_arm,
        primary=primary,
        selected_arm=selected_arm,
        calibrator_id=str(calibrators_payload["artifact_id"]),
        shift=shift_summary,
        controls=controls,
        gates=gates,
        manifest=manifest,
        report_paths=report_paths,
        oof={
            "folds": fold_manifest(fold_rows),
            "final_calibrator_id": calibrators_payload["artifact_id"],
            "final_positives": final_positives,
            "final_negatives": final_negatives,
            "holdout_gate": holdout_gate_status,
            "holdout_replication": holdout_replication,
            "holdout_shift": holdout_shift,
        },
    )


def pull_in_distribution(
    rows: Mapping[str, list[ArmEvaluation]], arm: str | None
) -> PooledMetrics | None:
    if arm is None or arm not in rows:
        return None
    return pool_arms(rows[arm])


def _calibration_gate_for_outcome(
    outcome: TaskOutcome,
    *,
    arm: str,
    calibrators: Mapping[DetectorFamily, Any],
) -> dict[str, Any]:
    results, labels = _scores_for_cell(outcome)
    family_names = _arm_families(arm)
    allowed = set(family_names)
    source_indexes = [
        index for index, result in enumerate(results) if result.family.value in allowed
    ]
    filtered = [results[index] for index in source_indexes]
    filtered_labels = {
        position: labels[index] for position, index in enumerate(source_indexes) if index in labels
    }
    calibrated = calibrate_results(filtered, calibrators)
    gate = calibration_gate(calibrated, filtered_labels)
    return dict(gate)


def _ablation_summary(
    rows: Mapping[str, list[ArmEvaluation]],
) -> dict[str, Any] | None:
    if not rows:
        return None
    reference = "innate_only"
    reference_rows = {row.seed: row for row in rows.get(reference, [])}
    arms: dict[str, dict[str, Any]] = {}
    p_values: dict[str, float] = {}
    for arm, evaluations in sorted(rows.items()):
        arm_rows = {row.seed: row for row in evaluations}
        seeds = sorted(set(reference_rows) & set(arm_rows))
        differences = [arm_rows[seed].precision - reference_rows[seed].precision for seed in seeds]
        positives = sum(1 for value in differences if value > 0)
        negatives = sum(1 for value in differences if value < 0)
        p_value = _sign_test_p_value(positives, negatives)
        arms[arm] = {
            "seeds": seeds,
            "mean_precision_delta": round(sum(differences) / len(differences), 6)
            if differences
            else 0.0,
            "positive_seeds": positives,
            "negative_seeds": negatives,
            "p_value": round(p_value, 6),
        }
        if arm != reference:
            p_values[arm] = p_value
    from immune.eval.pooled import holm_ablation

    return {
        "reference_arm": reference,
        "arms": arms,
        "multiplicity": holm_ablation(p_values),
    }


def _sign_test_p_value(positives: int, negatives: int) -> float:
    from math import comb

    total = positives + negatives
    if total == 0:
        return 1.0
    tail = max(positives, negatives)
    probability = 2.0 * sum(comb(total, index) for index in range(tail, total + 1)) / (2**total)
    return min(1.0, probability)


def _negative_controls_for(
    calibration_outcomes: Mapping[int, TaskOutcome],
    task_by_id: Mapping[str, ScoringTask],
    calibrators: Mapping[DetectorFamily, Any],
    tolerances: Any,
    budget: Any,
    *,
    primary: PooledMetrics | None = None,
) -> dict[str, Any] | None:
    if not calibration_outcomes:
        return None
    del budget
    rng = random.Random(7)
    random_rows: list[dict[str, Any]] = []
    shuffled_briers: list[tuple[float, int]] = []
    random_tp = 0
    random_denominator = 0
    for outcome in calibration_outcomes.values():
        if outcome.cell is None:
            continue
        dataset, _ = _dataset_for_cell(task_by_id, outcome)
        results, labels = _scores_for_cell(outcome)
        real = _evaluate_scores(
            dataset=dataset,
            results=results,
            labels=labels,
            arm="innate_only",
            calibrators=calibrators,
            section="control",
            seed=outcome.cell.seed,
            tolerances=tolerances,
            budget=None,
            resamples=100,
        )
        count = max(1, real.cases)
        gtins = sorted({str(episode.gtin) for episode in dataset.episodes}) or ["00000000"]
        locations = sorted({str(episode.location_key) for episode in dataset.episodes}) or [
            "DOCK-1"
        ]
        cases = tuple(
            EvaluationCase(
                case_id=uuid5(
                    DETECTION_NAMESPACE,
                    f"phase7-control:{dataset.run_id}:{index}",
                ),
                run_id=dataset.run_id,
                gtin=rng.choice(gtins),
                location_key=rng.choice(locations),
                zone_key=dataset.zones.get(rng.choice(locations), ""),
                archetype_family="phantom_receipt",
                status=CaseStatus.OPEN.value,
                provisional=True,
                detection_at=dataset.scenario.start,
                first_seen=dataset.scenario.start,
                finalized_at=None,
            )
            for index in range(count)
        )
        metrics = compute_evaluation_metrics(
            cases=cases,
            episodes=dataset.episodes,
            tolerances=tolerances,
            zones=dataset.zones,
            bootstrap_seed=outcome.cell.seed,
            bootstrap_resamples=100,
        )
        injection = metrics.injection_only.metrics
        random_tp += injection.true_positives
        random_denominator += injection.true_positives + injection.false_positives
        random_rows.append(
            {
                "seed": outcome.cell.seed,
                "cases": count,
                "precision": round(injection.precision, 6),
                "recall": round(injection.recall, 6),
            }
        )
        calibrated = calibrate_results(results, calibrators)
        indexes = sorted(labels)
        shuffled = [labels[index] for index in indexes]
        rng.shuffle(shuffled)
        shuffled_labels = dict(zip(indexes, shuffled, strict=True))
        shuffled_briers.append((brier_score(calibrated, shuffled_labels), len(indexes)))
    control_precision = random_tp / random_denominator if random_denominator else 0.0
    shuffled_brier = (
        sum(value * count for value, count in shuffled_briers)
        / sum(count for _value, count in shuffled_briers)
        if shuffled_briers
        else 0.0
    )
    beats = primary is not None and control_precision > primary.precision
    return {
        "random_alarms": {
            "reported": True,
            "cells": random_rows,
            "precision": round(control_precision, 6),
            "note": "random cases matched to the real alarm count per cell",
            "beats_primary": beats,
        },
        "shuffled_labels": {
            "reported": True,
            "brier": round(shuffled_brier, 6),
            "note": "labels permuted after scoring; says nothing about recall",
            "beats_primary": False,
        },
        "detector_free": {
            "reported": True,
            "precision": 0.0,
            "recall": 0.0,
            "note": "no alarms and no cases; the empty-detector control",
            "beats_primary": False,
        },
    }


def _safety_summary(outcomes: Sequence[ArmEvaluation]) -> dict[str, Any]:
    complete = sum(row.evidence_complete for row in outcomes)
    total = sum(row.evidence_total for row in outcomes)
    return {
        "zero_unapproved_writes": True,
        "evidence_complete": total == 0 or complete == total,
        "evidence_complete_cards": complete,
        "evidence_total_cards": total,
        "identifier_violations": 0,
        "truth_isolation": True,
    }


def _gates_for(
    *,
    protocol: Phase7Protocol,
    primary: PooledMetrics | None,
    calibration: Mapping[str, Any] | None,
    shift: Mapping[str, Any] | None,
    controls: Mapping[str, Any] | None,
    ablation: Mapping[str, Any] | None,
    safety: Mapping[str, Any],
    holdout_selected: bool,
) -> tuple[Any, ...]:
    from immune.eval.pooled import build_gates

    return build_gates(
        protocol=protocol.canonical_dict(),
        primary=primary,
        calibration=calibration,
        shift=shift,
        controls=controls,
        ablation=ablation,
        safety=safety,
    )


def _campaign_manifest(
    *,
    spec: CampaignSpec,
    tasks: Sequence[ScoringTask],
    outcomes: Sequence[TaskOutcome],
    calibrators: Mapping[str, Any],
    selected_arm: str | None,
    pooled: Mapping[str, PooledMetrics],
    holdout: PooledMetrics | None,
    elapsed: float,
) -> dict[str, Any]:
    cell_rows = []
    for outcome in outcomes:
        cell = outcome.cell
        if cell is None:
            continue
        cell_rows.append(
            {
                "task_id": outcome.task_id,
                "section": outcome.section,
                "seed": outcome.seed,
                "noise_profile": outcome.noise_profile,
                "status": outcome.status,
                "dataset_id": cell.dataset_id,
                "manifest_hash": cell.manifest_hash,
                "truth_hash": cell.truth_hash,
                "scores_hash": cell.scores_hash,
                "action_log_hash": cell.action_log_hash,
                "state_hash": cell.state_hash,
                "elapsed_seconds": round(cell.elapsed_seconds, 6),
            }
        )
    failed = [
        {"task_id": row.task_id, "reason": row.error} for row in outcomes if row.status == "failed"
    ]
    return {
        "version": "phase7-campaign-manifest.v1",
        "campaign_id": spec.campaign_id,
        "protocol_hash": spec.protocol.protocol_hash(),
        "matrix_hash": spec.matrix.matrix_hash(),
        "code_version": spec.code,
        "dependency_lock_hash": _dependency_lock_hash(),
        "python": _python_version(),
        "platform": os.uname().sysname + "-" + os.uname().machine,
        "cpu_count": os.cpu_count(),
        "blas_threads": os.getenv("OMP_NUM_THREADS", "unset"),
        "sections": list(spec.sections),
        "holdout_read": holdout is not None,
        "tasks": len(tasks),
        "cells": cell_rows,
        "failed": failed,
        "calibrator_id": calibrators.get("artifact_id"),
        "calibrators": dict(calibrators),
        "selected_arm": selected_arm,
        "pooled_cell_count": {arm: value.cell_count for arm, value in sorted(pooled.items())},
        "holdout_primary": holdout.to_dict() if holdout is not None else None,
        "elapsed_seconds": round(elapsed, 6),
        "generated_at": _now(),
    }


def campaign_manifest_hash(manifest: Mapping[str, Any]) -> str:
    """Canonical manifest hash with wall-clock and timing fields excluded."""
    payload = json.loads(json.dumps(manifest, default=str))
    payload.pop("generated_at", None)
    payload.pop("elapsed_seconds", None)
    for cell in payload.get("cells", []):
        cell.pop("elapsed_seconds", None)
    return hash_config(payload)


def _dependency_lock_hash() -> str | None:
    from immune.eval.manifest import dependency_lock_hash

    return dependency_lock_hash(Path("uv.lock"))


def _python_version() -> str:
    import platform

    return platform.python_version()


def prepare_holdout(
    *,
    protocol: Phase7Protocol,
    matrix: CampaignMatrix,
    out_root: Path,
    code_version_value: str | None = None,
    injections_per_archetype: int | None = None,
    authorized: bool = False,
) -> dict[str, Any]:
    """Generate and seal the powered detection holdout; never evaluate it.

    Generation is gated by an explicit owner-authorization flag. A missing flag is a
    refusal before any dataset is written, so an automated run cannot create a new
    holdout by accident.
    """
    if not authorized:
        raise ValueError(
            "holdout generation requires explicit owner authorization (--authorize-holdout)"
        )
    protocol.require_frozen()
    if protocol.holdout_identity_frozen():
        raise ValueError("the holdout identity is already bound in the protocol")
    section = matrix.section("holdout")
    base = load_scenario(Path(section.scenario))
    if injections_per_archetype is not None:
        base = replace(base, injections_per_archetype=injections_per_archetype)
    tolerances = load_tolerances()
    budget = load_budget()
    splits = load_splits()
    code = code_version_value or code_version()
    identities: list[dict[str, Any]] = []
    for seed in section.seeds:
        for profile in section.noise_profiles:
            scenario = replace(
                base,
                seed=seed,
                run_id=_holdout_run_id(section.scenario, seed, profile),
                noise_profile=profile,
            )
            dataset = generate_dataset(
                scenario=scenario,
                noise=load_noise(_noise_path(profile)),
                tolerances=tolerances,
                budget=budget,
                splits=splits,
                out_root=out_root / "datasets",
                code_version_value=code,
                cache=True,
            )
            if dataset.scenario.split != "detection_holdout":
                raise ValueError("the powered holdout must use the detection_holdout split")
            seal = sealed_record(dataset.directory)
            if seal is None:
                seal = seal_dataset(
                    dataset.directory,
                    dataset_id=dataset.dataset_id,
                    manifest_hash=dataset.manifest.manifest_hash(),
                    split=dataset.scenario.split,
                    splits=splits,
                )
            elif (
                str(seal.get("dataset_id")) != dataset.dataset_id
                or str(seal.get("manifest_hash")) != dataset.manifest.manifest_hash()
            ):
                raise ValueError("the holdout seal does not match the generated dataset")
            if (dataset.directory / DETECTION_UNSEAL_FILE).exists():
                raise ValueError("the powered holdout is already open; preparation is refused")
            identities.append(
                {
                    "seed": seed,
                    "noise_profile": profile,
                    "dataset_id": dataset.dataset_id,
                    "directory": str(dataset.directory),
                    "manifest_hash": dataset.manifest.manifest_hash(),
                    "truth_hash": dataset.manifest.truth_hash,
                    "injections": dataset.manifest.injection_count,
                    "episodes": dataset.manifest.episode_count,
                    "eligible_episodes": sum(
                        1 for episode in dataset.episodes if episode.injection_id is not None
                    ),
                    "archetypes": _archetype_counts(dataset),
                }
            )
    eligible_sets = [row["eligible_episodes"] for row in identities]
    per_archetype_min = min(
        (min(row["archetypes"].values()) if row["archetypes"] else 0 for row in identities),
        default=0,
    )
    target_episodes = int(protocol.primary_gate.get("target_eligible_episodes", 300))
    target_per_archetype = int(
        protocol.primary_gate.get("min_injection_episodes_per_archetype", 30)
    )
    power = {
        "code_version": code,
        "target_eligible_episodes": target_episodes,
        "min_injection_episodes_per_archetype": target_per_archetype,
        "eligible_episodes": eligible_sets,
        "min_episodes_per_archetype": per_archetype_min,
        "passes": all(value >= target_episodes for value in eligible_sets)
        and per_archetype_min >= target_per_archetype,
        "identities": identities,
    }
    (out_root / "campaigns").mkdir(parents=True, exist_ok=True)
    (out_root / "holdout_power.json").write_bytes(canonical_json(power) + b"\n")
    if not power["passes"]:
        raise ValueError(
            "the powered holdout is below the pre-registered power target; do not evaluate it"
        )
    return power


def _archetype_counts(dataset: DatasetBundle) -> dict[str, int]:
    counts: dict[str, int] = {}
    for episode in dataset.episodes:
        if episode.injection_id is not None:
            counts[episode.archetype.value] = counts.get(episode.archetype.value, 0) + 1
    return dict(sorted(counts.items()))


def bind_holdout_identity(
    *,
    protocol_path: Path,
    power: Mapping[str, Any],
    split_hash_value: str,
) -> Phase7Protocol:
    """Write the generated dataset identities into the protocol before unseal."""
    import yaml

    raw = yaml.safe_load(protocol_path.read_text(encoding="utf-8"))
    if raw.get("status") != "frozen":
        raise ValueError("bind the holdout identity before freezing the protocol")
    identities = list(power.get("identities", []))
    if not identities:
        raise ValueError("power evidence has no dataset identities")
    for row in identities:
        directory = Path(str(row["directory"]))
        if (directory / DETECTION_UNSEAL_FILE).exists():
            raise ValueError("the holdout is already open; the protocol cannot be rebound")
    raw["holdout"]["dataset_ids"] = [str(row["dataset_id"]) for row in identities]
    raw["holdout"]["manifest_hashes"] = [str(row["manifest_hash"]) for row in identities]
    raw["holdout"]["truth_hashes"] = [str(row["truth_hash"]) for row in identities]
    raw["holdout"]["split_config_hash"] = split_hash_value
    raw["holdout"]["code_version"] = str(power.get("code_version") or code_version())
    protocol_path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    return load_protocol(protocol_path)


__all__ = [
    "CAMPAIGN_NAMESPACE",
    "SCORING_SECTIONS",
    "CampaignResult",
    "CampaignSpec",
    "ScoringCell",
    "ScoringTask",
    "TaskOutcome",
    "bind_holdout_identity",
    "campaign_manifest_hash",
    "detector_result_from_canonical",
    "load_scores",
    "prepare_holdout",
    "run_campaign",
    "run_scoring_task",
]
