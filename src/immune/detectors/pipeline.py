"""Deterministic Phase 4 detection pipeline.

The pipeline is truth-free. It consumes finalized feature vectors, an immutable baseline
artifact and the calibrated family configuration, then emits ``DetectorResult`` values for
the application alarm factory. Stage 1 scores every finalized window; Stage 2 runs only on
rate-limited candidate windows. The same inputs produce the same output ordering and scores.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from immune.detectors.baseline import BASELINE_FEATURES, BaselineArtifact
from immune.detectors.features import feature_schema_hash as current_feature_schema_hash
from immune.detectors.innate import TaskContext, detect_innate
from immune.detectors.signals import (
    detect_dwell_sequence,
    detect_poisson_residual,
    detect_residual_z,
)
from immune.detectors.zoo import (
    detect_isolation_forest,
    detect_lof,
    detect_mcd,
    detect_v_detector,
    fit_v_detector,
)
from immune.domain.detection import (
    BaselineConfig,
    DetectorFamily,
    DetectorResult,
    FamiliesConfig,
    FeatureVector,
)
from immune.domain.events import EventPayload
from immune.domain.twin_v2 import TwinStateV2

_SCALE = Decimal("0.000001")


def _q(value: Decimal) -> Decimal:
    return value.quantize(_SCALE)


@dataclass(frozen=True, slots=True)
class DetectionConfig:
    baseline: BaselineConfig
    families: FamiliesConfig
    stage1_features: tuple[str, ...] = BASELINE_FEATURES
    stage2_threshold_quantile: float = 0.99
    seed: int = 17

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "baseline": self.baseline.canonical_dict(),
            "families": self.families.canonical_dict(),
            "stage1_features": list(self.stage1_features),
            "stage2_threshold_quantile": f"{self.stage2_threshold_quantile:.6f}",
            "seed": self.seed,
            "feature_schema_hash": current_feature_schema_hash(),
        }


@dataclass(frozen=True, slots=True)
class DetectionRun:
    results: tuple[DetectorResult, ...]
    innate_results: tuple[DetectorResult, ...]
    stage1_results: tuple[DetectorResult, ...]
    stage2_results: tuple[DetectorResult, ...]
    candidate_windows: int
    scored_windows: int
    family_counts: Mapping[str, int]
    baseline_artifact_id: str
    feature_schema_hash: str
    candidate_rate: Mapping[str, int]
    evidence_complete: int
    evidence_total: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "results": len(self.results),
            "innate_results": len(self.innate_results),
            "stage1_results": len(self.stage1_results),
            "stage2_results": len(self.stage2_results),
            "candidate_windows": self.candidate_windows,
            "scored_windows": self.scored_windows,
            "family_counts": dict(sorted(self.family_counts.items())),
            "baseline_artifact_id": self.baseline_artifact_id,
            "feature_schema_hash": self.feature_schema_hash,
            "candidate_rate": dict(sorted(self.candidate_rate.items())),
            "evidence_complete": self.evidence_complete,
            "evidence_total": self.evidence_total,
        }


def _max_stage1_score(vector: FeatureVector, baseline: BaselineArtifact) -> Decimal:
    best = Decimal("0")
    for feature in BASELINE_FEATURES:
        score = baseline.score(vector, feature)
        if score is not None and abs(score.z) > abs(best):
            best = score.z
    return best


def _candidate_vectors(
    vectors: Sequence[FeatureVector],
    baseline: BaselineArtifact,
    families: FamiliesConfig,
) -> tuple[FeatureVector, ...]:
    rate = families.candidate_rate
    ranked: dict[tuple[str, datetime], list[tuple[Decimal, FeatureVector]]] = defaultdict(list)
    for vector in vectors:
        if vector.window_type != "hourly":
            continue
        score = _max_stage1_score(vector, baseline)
        if abs(score) < rate.stage2_min_score:
            continue
        ranked[(vector.zone_key, vector.window_start)].append((abs(score), vector))
    selected: list[FeatureVector] = []
    for key in sorted(ranked):
        rows = sorted(
            ranked[key],
            key=lambda item: (
                -item[0],
                item[1].gtin,
                item[1].location_key,
                str(item[1].feature_window_id),
            ),
        )
        selected.extend(vector for _score, vector in rows[: rate.per_zone_per_hour])
    if len(selected) > rate.per_run_per_hour:
        selected = selected[: rate.per_run_per_hour]
    selected.sort(key=lambda row: (row.window_start, row.entity_key, str(row.feature_window_id)))
    return tuple(selected)


def _rate_limit(
    results: Sequence[DetectorResult],
    families: FamiliesConfig,
) -> tuple[DetectorResult, ...]:
    rate = families.candidate_rate
    per_zone_hour: Counter[tuple[str, datetime]] = Counter()
    per_run_hour: Counter[datetime] = Counter()
    seen: set[tuple[str, str, str, str, str, str, datetime]] = set()
    seen_entity: Counter[tuple[str, str, str]] = Counter()
    kept: list[DetectorResult] = []
    ordered = sorted(
        results,
        key=lambda row: (
            0 if row.family is DetectorFamily.INNATE else 1,
            -abs(row.score),
            row.evidence_window_start,
            row.family.value,
            row.gtin,
            row.location_key,
            str(row.feature_window_ids[0]) if row.feature_window_ids else "",
        ),
    )
    for result in ordered:
        hour = result.evidence_window_end.replace(minute=0, second=0, microsecond=0)
        duplicate_key = (
            result.family.value,
            result.archetype_family,
            result.reason_code.value,
            result.gtin,
            result.location_key,
            result.lot_id or "",
            hour,
        )
        if duplicate_key in seen:
            continue
        entity_key = (result.family.value, result.gtin, result.location_key)
        if (
            result.family is not DetectorFamily.INNATE
            and seen_entity[entity_key] >= rate.per_family_per_entity
        ):
            continue
        if result.family is not DetectorFamily.INNATE:
            zone_key = (result.zone_key or "GLOBAL", hour)
            if per_zone_hour[zone_key] >= rate.per_zone_per_hour:
                continue
            if per_run_hour[hour] >= rate.per_run_per_hour:
                continue
            per_zone_hour[zone_key] += 1
            per_run_hour[hour] += 1
        seen.add(duplicate_key)
        seen_entity[entity_key] += 1
        kept.append(result)
    kept.sort(
        key=lambda row: (
            row.evidence_window_start,
            row.family.value,
            row.gtin,
            row.location_key,
            str(row.feature_window_ids[0]) if row.feature_window_ids else "",
        )
    )
    return tuple(kept)


def _evidence_complete(result: DetectorResult) -> bool:
    return bool(
        result.artifact_id
        and result.feature_window_ids
        and result.feature_versions
        and result.state_hash
        and result.event_ids
        and result.feature_schema_version
    )


def run_detection(
    *,
    state: TwinStateV2,
    events: Sequence[EventPayload],
    vectors: Sequence[FeatureVector],
    baseline: BaselineArtifact,
    training_vectors: Sequence[FeatureVector],
    config: DetectionConfig,
    state_hash: str,
    task_context: TaskContext | None = None,
    known_locations: Sequence[str] | None = None,
    evaluation_at: datetime | None = None,
) -> DetectionRun:
    """Run innate + Stage 1 + candidate Stage 2 detection. Truth is never an input."""
    innate_results = detect_innate(
        state=state,
        events=events,
        state_hash=state_hash,
        task_context=task_context,
        known_locations=known_locations,
        evaluation_at=evaluation_at,
    )
    stage1_results: list[DetectorResult] = []
    if config.families.enabled(DetectorFamily.RESIDUAL_Z):
        stage1_results.extend(
            detect_residual_z(
                vectors,
                baseline=baseline,
                threshold=config.families.threshold(DetectorFamily.RESIDUAL_Z),
            )
        )
    if config.families.enabled(DetectorFamily.POISSON_RESIDUAL):
        stage1_results.extend(
            detect_poisson_residual(
                vectors,
                baseline=baseline,
                threshold=config.families.threshold(DetectorFamily.POISSON_RESIDUAL, "3.0"),
            )
        )
    if config.families.enabled(DetectorFamily.DWELL_SEQUENCE):
        stage1_results.extend(
            detect_dwell_sequence(
                vectors,
                baseline=baseline,
                threshold=config.families.threshold(DetectorFamily.DWELL_SEQUENCE, "3.0"),
            )
        )
    candidates = _candidate_vectors(vectors, baseline, config.families)
    stage2_results: list[DetectorResult] = []
    seed = config.seed
    if config.families.enabled(DetectorFamily.ISOLATION_FOREST):
        options = config.families.options(DetectorFamily.ISOLATION_FOREST)
        stage2_results.extend(
            detect_isolation_forest(
                training_vectors,
                candidates,
                max_trees=int(options.get("max_trees", 100)),
                seed=int(options.get("seed", seed)),
                training_manifest_hash=baseline.manifest.training_manifest_hash,
                feature_schema_hash=baseline.feature_schema_hash or current_feature_schema_hash(),
                threshold_quantile=config.stage2_threshold_quantile,
            )
        )
    if config.families.enabled(DetectorFamily.MCD):
        options = config.families.options(DetectorFamily.MCD)
        stage2_results.extend(
            detect_mcd(
                training_vectors,
                candidates,
                min_support=int(options.get("min_support", 30)),
                seed=seed,
                training_manifest_hash=baseline.manifest.training_manifest_hash,
                feature_schema_hash=baseline.feature_schema_hash or current_feature_schema_hash(),
                threshold_quantile=config.stage2_threshold_quantile,
            )
        )
    if config.families.enabled(DetectorFamily.LOF):
        options = config.families.options(DetectorFamily.LOF)
        stage2_results.extend(
            detect_lof(
                training_vectors,
                candidates,
                min_support=int(options.get("min_support", 30)),
                seed=seed,
                training_manifest_hash=baseline.manifest.training_manifest_hash,
                feature_schema_hash=baseline.feature_schema_hash or current_feature_schema_hash(),
                threshold_quantile=config.stage2_threshold_quantile,
            )
        )
    if config.families.enabled(DetectorFamily.V_DETECTOR):
        options = config.families.options(DetectorFamily.V_DETECTOR)
        model = fit_v_detector(
            training_vectors,
            repertoire_cap=int(options.get("repertoire_cap", 1000)),
            dimensions=int(options.get("dimensions", 5)),
            seed=seed,
            training_manifest_hash=baseline.manifest.training_manifest_hash,
            feature_schema_hash=baseline.feature_schema_hash or current_feature_schema_hash(),
        )
        stage2_results.extend(detect_v_detector(model, candidates))
    combined = [*innate_results, *stage1_results, *stage2_results]
    limited = _rate_limit(combined, config.families)
    counts = Counter(result.family.value for result in limited)
    complete = sum(1 for result in limited if _evidence_complete(result))
    return DetectionRun(
        results=limited,
        innate_results=tuple(innate_results),
        stage1_results=tuple(stage1_results),
        stage2_results=tuple(stage2_results),
        candidate_windows=len(candidates),
        scored_windows=len([vector for vector in vectors if vector.window_type == "hourly"]),
        family_counts=dict(counts),
        baseline_artifact_id=baseline.artifact_id,
        feature_schema_hash=current_feature_schema_hash(),
        candidate_rate={
            "per_zone_per_hour": config.families.candidate_rate.per_zone_per_hour,
            "per_run_per_hour": config.families.candidate_rate.per_run_per_hour,
            "candidate_windows": len(candidates),
        },
        evidence_complete=complete,
        evidence_total=len(limited),
    )


__all__ = [
    "DetectionConfig",
    "DetectionRun",
    "run_detection",
]
