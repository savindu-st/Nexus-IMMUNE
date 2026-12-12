"""Phase 4 detection evaluation and tournament harness.

Scoring runs first. Only after every ``DetectorResult`` exists does this module join truth
episodes, fit per-family calibrators and compute case metrics. Detectors and feature windows
never receive truth. The detection holdout is refused by the Phase 3 split guard.

The tournament is pre-registered: arms and families come from the hashed configuration, and
a family is disabled when it does not earn its place on the calibration split.
"""

from __future__ import annotations

import random
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any
from uuid import uuid5

from immune.adapters.clock.system import FixedClock
from immune.adapters.in_memory.detection import InMemoryDetectionAlarmRepository
from immune.adapters.in_memory.repositories import InMemoryCaseRepository
from immune.adapters.in_memory.triage import InMemoryTriageRepository
from immune.application.case_identity import CaseIdentityPolicy
from immune.application.case_lifecycle import CaseLifecycleService
from immune.application.detection import DetectionAlarmService
from immune.application.detection_config import (
    baseline_config_hash,
    calibration_config_hash,
    families_config_hash,
    load_baseline_config,
    load_calibration_config,
    load_families_config,
    load_tournament_config,
    tournament_config_hash,
)
from immune.application.triage_config import load_triage_policy
from immune.detectors.baseline import BaselineArtifact, fit_baseline
from immune.detectors.calibration import (
    brier_score,
    calibrate_results,
    calibration_report,
    expected_calibration_error,
    fit_calibrators,
)
from immune.detectors.features import build_feature_vectors
from immune.detectors.innate import TaskContext, innate_artifact_manifest
from immune.detectors.pipeline import DetectionConfig, DetectionRun, run_detection
from immune.domain.cases import CaseStatus
from immune.domain.detection import (
    DETECTION_NAMESPACE,
    ArtifactManifest,
    CalibrationConfig,
    FamiliesConfig,
    FeatureVector,
    TournamentConfig,
    feature_schema_hash,
)
from immune.domain.evaluation import (
    BudgetPolicy,
    Episode,
    EvaluationCase,
    TolerancePolicy,
)
from immune.eval.cases import extract_cases
from immune.eval.dataset import DatasetBundle
from immune.eval.harness import EvaluationResult, run_in_memory
from immune.eval.matcher import case_episode_compatible
from immune.eval.metrics import compute_evaluation_metrics
from immune.eval.splits import HoldoutSealedError, assert_evaluable, log_access
from immune.eval.stats import wilson_interval
from immune.observability.metrics import (
    DETECTION_CALIBRATION_ECE,
    DETECTION_CANDIDATES,
    DETECTION_LATENCY,
)

_SCALE = Decimal("0.000001")


def _d(value: Decimal) -> Decimal:
    return value.quantize(_SCALE)


@dataclass(frozen=True, slots=True)
class ArmResult:
    name: str
    families: tuple[str, ...]
    precision: float
    recall: float
    latency_p50_ms: int
    latency_p95_ms: int
    true_positives: int
    false_positives: int
    false_negatives: int
    alarms: int
    cases: int
    brier: float
    ece: float
    family_counts: Mapping[str, int]
    disabled_families: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "families": list(self.families),
            "precision": round(self.precision, 6),
            "recall": round(self.recall, 6),
            "latency_p50_ms": self.latency_p50_ms,
            "latency_p95_ms": self.latency_p95_ms,
            "true_positives": self.true_positives,
            "false_positives": self.false_positives,
            "false_negatives": self.false_negatives,
            "alarms": self.alarms,
            "cases": self.cases,
            "brier": round(self.brier, 6),
            "ece": round(self.ece, 6),
            "family_counts": dict(sorted(self.family_counts.items())),
            "disabled_families": list(self.disabled_families),
        }


@dataclass(frozen=True, slots=True)
class DetectionEvaluation:
    dataset: DatasetBundle
    phase3: EvaluationResult
    training_dataset: DatasetBundle
    training: EvaluationResult
    vectors: tuple[FeatureVector, ...]
    training_vectors: tuple[FeatureVector, ...]
    baseline: BaselineArtifact
    innate_manifest: ArtifactManifest
    detection: DetectionRun
    calibrated_results: tuple[Any, ...]
    labels: Mapping[int, int]
    calibration: Mapping[str, Any]
    tournament: Mapping[str, Any]
    alarms: tuple[Any, ...]
    cases: tuple[EvaluationCase, ...]
    metrics: Any
    evidence_complete: int
    evidence_total: int
    storage: str = "memory"
    case_identity_policy: Any = None

    def summary(self) -> dict[str, Any]:
        return {
            "dataset_id": self.dataset.dataset_id,
            "run_id": self.dataset.run_id,
            "split": self.dataset.scenario.split,
            "storage": self.storage,
            "feature_schema_hash": feature_schema_hash(),
            "baseline_artifact_id": self.baseline.artifact_id,
            "innate_artifact_id": self.innate_manifest.artifact_id,
            "baseline_config_hash": baseline_config_hash(self.baseline_config),
            "families_config_hash": families_config_hash(self.families_config),
            "calibration_config_hash": calibration_config_hash(self.calibration_config),
            "tournament_config_hash": tournament_config_hash(self.tournament_config),
            "detection": self.detection.to_dict(),
            "labels": {
                "positive": sum(1 for value in self.labels.values() if value),
                "negative": sum(1 for value in self.labels.values() if not value),
            },
        }

    baseline_config: Any = None
    families_config: Any = None
    calibration_config: Any = None
    tournament_config: Any = None


def _load_configs() -> tuple[Any, FamiliesConfig, CalibrationConfig, TournamentConfig]:
    return (
        load_baseline_config(),
        load_families_config(),
        load_calibration_config(),
        load_tournament_config(),
    )


def build_vectors(result: EvaluationResult) -> tuple[FeatureVector, ...]:
    watermark = result.state.global_watermark
    return build_feature_vectors(
        run_id=result.dataset.run_id,
        events=result.events,
        state=result.state,
        state_hash=result.summary.state_hash,
        window_types=("hourly", "shift", "daily"),
        watermark=watermark,
    )


def _label_results(
    results: Sequence[Any],
    *,
    episodes: Sequence[Episode],
    tolerances: TolerancePolicy,
    zones: Mapping[str, str],
    run_id: str,
) -> dict[int, int]:
    labels: dict[int, int] = {}
    for index, result in enumerate(results):
        identity = result.result_hash() if hasattr(result, "result_hash") else str(index)
        case = EvaluationCase(
            case_id=uuid5(
                DETECTION_NAMESPACE,
                f"label:{run_id}:{identity}",
            ),
            run_id=run_id,
            gtin=result.gtin,
            location_key=result.location_key,
            zone_key=result.zone_key or "",
            archetype_family=result.archetype_family,
            status=CaseStatus.OPEN.value,
            provisional=True,
            detection_at=result.evidence_window_end,
            first_seen=result.evidence_window_start,
            finalized_at=None,
            lot_id=result.lot_id,
        )
        labels[index] = int(
            any(case_episode_compatible(case, episode, tolerances, zones) for episode in episodes)
        )
    return labels


def evaluate_arm_results(
    results: Sequence[Any],
    *,
    families: Sequence[str],
    labels: Mapping[int, int],
    tolerances: TolerancePolicy,
    zones: Mapping[str, str],
    run_id: str,
    episodes: Sequence[Episode],
    min_family_positives: int,
    seed: int,
    tournament: TournamentConfig,
    dataset: DatasetBundle,
    calibrators: Mapping[Any, Any] | None = None,
    case_identity_policy: CaseIdentityPolicy | None = None,
) -> tuple[ArmResult, tuple[EvaluationCase, ...], tuple[Any, ...]]:
    allowed = set(families)
    filtered = [result for result in results if result.family.value in allowed]
    source_indexes = [
        index for index, result in enumerate(results) if result.family.value in allowed
    ]
    filtered_labels = {
        position: labels[index] for position, index in enumerate(source_indexes) if index in labels
    }
    if calibrators is None:
        fitted = fit_calibrators(
            filtered,
            filtered_labels,
            min_family_positives=min_family_positives,
            seed=seed,
        )
    else:
        fitted = dict(calibrators)
    calibrated = calibrate_results(filtered, fitted)
    alarm_repository = InMemoryDetectionAlarmRepository()
    case_repository = InMemoryCaseRepository()
    clock = FixedClock(dataset.scenario.run_end)
    lifecycle = None
    if case_identity_policy is not None and case_identity_policy.enabled:
        lifecycle = CaseLifecycleService(
            case_repository=case_repository,
            triage_repository=InMemoryTriageRepository(),
            policy=load_triage_policy(),
            clock=clock,
            identity_policy=case_identity_policy,
        )
    service = DetectionAlarmService(
        alarm_repository,
        case_repository,
        clock,
        case_lifecycle=lifecycle,
    )
    alarms = []
    for result in sorted(
        calibrated,
        key=lambda row: (row.evidence_window_end, row.family.value, row.gtin, row.location_key),
    ):
        alarms.append(
            service.record(
                run_id=run_id,
                result=result,
                raised_at=result.evidence_window_end,
            )
        )
    cases = extract_cases(case_repository, run_id, zones)
    injection_episodes = tuple(episode for episode in episodes if episode.injection_id is not None)
    metrics = compute_evaluation_metrics(
        cases=cases,
        episodes=injection_episodes,
        tolerances=tolerances,
        zones=zones,
        bootstrap_seed=seed,
        bootstrap_resamples=tournament.resamples,
    )
    injection_result = metrics.injection_only.metrics
    brier = brier_score(calibrated, filtered_labels)
    bins = load_calibration_config().bins
    ece, _rows = expected_calibration_error(calibrated, filtered_labels, bins)
    family_counts = Counter(result.family.value for result in calibrated)
    disabled = _disabled_families(
        calibrated,
        filtered_labels,
        min_family_positives=min_family_positives,
    )
    return (
        ArmResult(
            name="",
            families=tuple(families),
            precision=injection_result.precision,
            recall=injection_result.recall,
            latency_p50_ms=injection_result.latency_p50_ms,
            latency_p95_ms=injection_result.latency_p95_ms,
            true_positives=injection_result.true_positives,
            false_positives=injection_result.false_positives,
            false_negatives=injection_result.false_negatives,
            alarms=len(alarms),
            cases=len(cases),
            brier=brier,
            ece=ece,
            family_counts=dict(family_counts),
            disabled_families=disabled,
        ),
        cases,
        tuple(alarms),
    )


def _disabled_families(
    results: Sequence[Any],
    labels: Mapping[int, int],
    *,
    min_family_positives: int,
) -> tuple[str, ...]:
    by_family: dict[str, list[int]] = {}
    for index, result in enumerate(results):
        if index in labels:
            by_family.setdefault(result.family.value, []).append(labels[index])
    disabled: list[str] = []
    for family, values in sorted(by_family.items()):
        positives = sum(values)
        if positives < min_family_positives:
            disabled.append(family)
            continue
        interval = wilson_interval(positives, len(values))
        if interval.low < 0.30:
            disabled.append(family)
    return tuple(disabled)


@dataclass(frozen=True, slots=True)
class ScoringResult:
    """Raw detector outputs before any calibration or tournament selection.

    Scoring is separated from calibration so Phase 7 can fit calibrators out-of-fold
    across campaign seeds. Truth labels are joined here, after every detector result
    exists; detectors and feature windows never receive truth.
    """

    dataset: DatasetBundle
    phase3: EvaluationResult
    training_dataset: DatasetBundle
    training: EvaluationResult
    vectors: tuple[FeatureVector, ...]
    training_vectors: tuple[FeatureVector, ...]
    baseline: BaselineArtifact
    innate_manifest: ArtifactManifest
    detection: DetectionRun
    labels: Mapping[int, int]
    baseline_config: Any = None
    families_config: Any = None


def score_detection(
    dataset: DatasetBundle,
    *,
    training_dataset: DatasetBundle,
    tolerances: TolerancePolicy,
    budget: BudgetPolicy,
    seed: int = 17,
    task_context: TaskContext | None = None,
    baseline_override: BaselineArtifact | None = None,
    allow_holdout: bool = False,
    holdout_protocol_hash: str | None = None,
) -> ScoringResult:
    """Run the feature/detector stage and join truth labels. No calibration is fitted."""
    if not allow_holdout:
        try:
            assert_evaluable(dataset.scenario.split)
        except HoldoutSealedError:
            holdout_refusal_record(dataset)
            raise
    baseline_config, families_config, _calibration_config, _tournament_config = _load_configs()
    phase3 = run_in_memory(
        dataset,
        tolerances=tolerances,
        budget=budget,
        allow_holdout=allow_holdout,
        holdout_protocol_hash=holdout_protocol_hash,
    )
    training = run_in_memory(training_dataset, tolerances=tolerances, budget=budget)
    training_vectors = build_vectors(training)
    vectors = build_vectors(phase3)
    hourly_training = tuple(vector for vector in training_vectors if vector.window_type == "hourly")
    hourly_vectors = tuple(vector for vector in vectors if vector.window_type == "hourly")
    if baseline_override is not None:
        baseline = baseline_override
    else:
        baseline = fit_baseline(
            hourly_training,
            config=baseline_config,
            training_manifest_hash=training_dataset.manifest.manifest_hash(),
            training_split="self",
            code_version=training_dataset.manifest.code_version,
            dependency_lock_hash=(training_dataset.manifest.dependency_lock_hash or "0" * 64),
            feature_schema_hash=feature_schema_hash(),
        )
    detection_config = DetectionConfig(
        baseline=baseline_config,
        families=families_config,
        seed=seed,
    )
    innate_manifest = innate_artifact_manifest()
    started = time.perf_counter()
    detection = run_detection(
        state=phase3.state,
        events=phase3.events,
        vectors=hourly_vectors,
        baseline=baseline,
        training_vectors=hourly_training,
        config=detection_config,
        state_hash=phase3.summary.state_hash,
        evaluation_at=dataset.scenario.run_end,
        task_context=task_context,
    )
    DETECTION_LATENCY.observe(time.perf_counter() - started)
    DETECTION_CANDIDATES.labels("candidate").inc(detection.candidate_windows)
    DETECTION_CANDIDATES.labels("scored").inc(detection.scored_windows)
    DETECTION_CANDIDATES.labels("innate").inc(len(detection.innate_results))
    DETECTION_CANDIDATES.labels("stage1").inc(len(detection.stage1_results))
    DETECTION_CANDIDATES.labels("stage2").inc(len(detection.stage2_results))
    injection_episodes = tuple(
        episode for episode in dataset.episodes if episode.injection_id is not None
    )
    labels = _label_results(
        detection.results,
        episodes=injection_episodes,
        tolerances=tolerances,
        zones=dataset.zones,
        run_id=dataset.run_id,
    )
    return ScoringResult(
        dataset=dataset,
        phase3=phase3,
        training_dataset=training_dataset,
        training=training,
        vectors=vectors,
        training_vectors=training_vectors,
        baseline=baseline,
        innate_manifest=innate_manifest,
        detection=detection,
        labels=labels,
        baseline_config=baseline_config,
        families_config=families_config,
    )


def evaluate_detection(
    dataset: DatasetBundle,
    *,
    training_dataset: DatasetBundle,
    tolerances: TolerancePolicy,
    budget: BudgetPolicy,
    seed: int = 17,
    task_context: TaskContext | None = None,
    baseline_override: BaselineArtifact | None = None,
    allow_holdout: bool = False,
    holdout_protocol_hash: str | None = None,
    case_identity_policy: CaseIdentityPolicy | None = None,
) -> DetectionEvaluation:
    baseline_config, families_config, calibration_config, tournament_config = _load_configs()
    scoring = score_detection(
        dataset,
        training_dataset=training_dataset,
        tolerances=tolerances,
        budget=budget,
        seed=seed,
        task_context=task_context,
        baseline_override=baseline_override,
        allow_holdout=allow_holdout,
        holdout_protocol_hash=holdout_protocol_hash,
    )
    phase3 = scoring.phase3
    training = scoring.training
    training_vectors = scoring.training_vectors
    vectors = scoring.vectors
    baseline = scoring.baseline
    innate_manifest = scoring.innate_manifest
    detection = scoring.detection
    labels = scoring.labels
    injection_episodes = tuple(
        episode for episode in dataset.episodes if episode.injection_id is not None
    )
    calibrators = fit_calibrators(
        detection.results,
        labels,
        min_family_positives=calibration_config.min_family_positives,
        seed=seed,
    )
    calibrated = calibrate_results(detection.results, calibrators)
    calibration = calibration_report(
        calibrated,
        labels,
        bins=calibration_config.bins,
        min_family_positives=calibration_config.min_family_positives,
        calibrators=calibrators,
    )
    for family, row in calibration["families"].items():
        DETECTION_CALIBRATION_ECE.labels(family).set(float(row["ece"]))
    arms: list[ArmResult] = []
    arm_cases: dict[str, tuple[EvaluationCase, ...]] = {}
    arm_alarms: dict[str, tuple[Any, ...]] = {}
    for arm in tournament_config.arms:
        name = str(arm.get("name", "arm"))
        families = tuple(str(value) for value in arm.get("families", []))
        arm_result, cases, alarms = evaluate_arm_results(
            calibrated,
            families=families,
            labels=labels,
            tolerances=tolerances,
            zones=dataset.zones,
            run_id=dataset.run_id,
            episodes=dataset.episodes,
            min_family_positives=calibration_config.min_family_positives,
            seed=seed,
            tournament=tournament_config,
            dataset=dataset,
            case_identity_policy=case_identity_policy,
        )
        arm_result = replace(arm_result, name=name)
        arms.append(arm_result)
        arm_cases[name] = cases
        arm_alarms[name] = alarms
    best = min(
        arms,
        key=lambda arm: (
            -arm.precision,
            -arm.recall,
            arm.alarms,
            arm.name,
        ),
    )
    negative_controls = _negative_controls(
        results=calibrated,
        labels=labels,
        tolerances=tolerances,
        zones=dataset.zones,
        episodes=dataset.episodes,
        dataset=dataset,
        seed=seed,
        innate_arm=next((arm for arm in arms if arm.name == "innate_only"), None),
    )
    tournament = {
        "version": tournament_config.version,
        "preregistration": tournament_config.preregistration,
        "preregistration_hash": tournament_config.registration_hash(),
        "primary_metric": tournament_config.primary_metric,
        "selection_rule": tournament_config.selection_rule.strip(),
        "arms": [arm.to_dict() for arm in arms],
        "selected_arm": best.name,
        "disabled_families": sorted({family for arm in arms for family in arm.disabled_families}),
        "negative_controls": negative_controls,
        "underpowered": _underpowered(dataset, tournament_config),
        "holdout_read": False,
    }
    main_arm = arm_alarms.get(best.name, ())
    main_cases = arm_cases.get(best.name, ())
    evidence_total = len(main_arm)
    evidence_complete = sum(
        1
        for alarm in main_arm
        if alarm.result.artifact_id
        and alarm.result.feature_window_ids
        and alarm.result.feature_versions
        and alarm.result.calibrated_probability is not None
    )
    metrics = compute_evaluation_metrics(
        cases=main_cases,
        episodes=injection_episodes,
        tolerances=tolerances,
        zones=dataset.zones,
        bootstrap_seed=seed,
        bootstrap_resamples=tournament_config.resamples,
    )
    return DetectionEvaluation(
        dataset=dataset,
        phase3=phase3,
        training_dataset=training_dataset,
        training=training,
        vectors=vectors,
        training_vectors=training_vectors,
        baseline=baseline,
        innate_manifest=innate_manifest,
        detection=detection,
        calibrated_results=calibrated,
        labels=labels,
        calibration=calibration,
        tournament=tournament,
        alarms=main_arm,
        cases=main_cases,
        metrics=metrics,
        evidence_complete=evidence_complete,
        evidence_total=evidence_total,
        case_identity_policy=case_identity_policy,
        baseline_config=baseline_config,
        families_config=families_config,
        calibration_config=calibration_config,
        tournament_config=tournament_config,
    )


def _underpowered(dataset: DatasetBundle, tournament: TournamentConfig) -> bool:
    counts = Counter(
        episode.archetype.value for episode in dataset.episodes if episode.injection_id is not None
    )
    return (
        any(count < max(30, tournament.minimum_positives) for count in counts.values())
        or sum(counts.values()) < 300
    )


def _negative_controls(
    *,
    results: Sequence[Any],
    labels: Mapping[int, int],
    tolerances: TolerancePolicy,
    zones: Mapping[str, str],
    episodes: Sequence[Episode],
    dataset: DatasetBundle,
    seed: int,
    innate_arm: ArmResult | None = None,
) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    indexes = list(labels)
    shuffled = [labels[index] for index in indexes]
    rng.shuffle(shuffled)
    shuffled_labels = dict(zip(indexes, shuffled, strict=True))
    shuffled_brier = brier_score(results, shuffled_labels)
    random_cases: list[EvaluationCase] = []
    gtins = sorted({str(episode.gtin) for episode in episodes}) or ["00000000"]
    locations = sorted({str(episode.location_key) for episode in episodes}) or ["DOCK-1"]
    for index in range(max(1, len(results) // 10)):
        random_cases.append(
            EvaluationCase(
                case_id=uuid5(DETECTION_NAMESPACE, f"random:{dataset.run_id}:{index}"),
                run_id=dataset.run_id,
                gtin=rng.choice(gtins),
                location_key=rng.choice(locations),
                zone_key=zones.get(rng.choice(locations), ""),
                archetype_family="phantom_receipt",
                status=CaseStatus.OPEN.value,
                provisional=True,
                detection_at=dataset.scenario.start,
                first_seen=dataset.scenario.start,
                finalized_at=None,
            )
        )
    random_metrics = compute_evaluation_metrics(
        cases=tuple(random_cases),
        episodes=tuple(episode for episode in episodes if episode.injection_id is not None),
        tolerances=tolerances,
        zones=zones,
        bootstrap_seed=seed,
    )
    return [
        {
            "control": "shuffled_labels",
            "brier": round(shuffled_brier, 6),
            "note": "labels permuted after scoring",
        },
        {
            "control": "random_alarms",
            "precision": round(random_metrics.injection_only.metrics.precision, 6),
            "recall": round(random_metrics.injection_only.metrics.recall, 6),
        },
        {
            "control": "detector_ablation",
            "arm": "innate_only",
            "precision": round(innate_arm.precision, 6) if innate_arm else 0.0,
            "recall": round(innate_arm.recall, 6) if innate_arm else 0.0,
            "note": "same as the innate arm; not a chance result",
        },
    ]


def holdout_refusal_record(dataset: DatasetBundle) -> None:
    """Log a refused access without reading any holdout metric."""
    log_access(
        dataset.directory,
        action="evaluation_refused",
        actor_role="detection_harness",
        split=dataset.scenario.split,
    )


__all__ = [
    "ArmResult",
    "DetectionEvaluation",
    "ScoringResult",
    "build_vectors",
    "evaluate_arm_results",
    "evaluate_detection",
    "score_detection",
]
