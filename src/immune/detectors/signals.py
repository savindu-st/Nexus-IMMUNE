"""Stage 1 signal families (SIG1-SIG6, DET2-DET3, DET6).

Every signal is a pure function of a finalized feature vector and a fitted baseline
artifact. Results carry the feature window identity, baseline context, shrinkage,
effective sample, score components and enumerated reason code. No truth is read.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from immune.detectors.baseline import BaselineArtifact, BaselineScore
from immune.domain.cases import EvidenceReason
from immune.domain.detection import (
    DETECTOR_POLICY_VERSION,
    DetectorFamily,
    DetectorResult,
    FeatureVector,
)

_SCALE = Decimal("0.000001")
_COUNT_FEATURES = (
    "event_count",
    "overdue_obligations",
    "duplicate_serial",
    "temp_breaches",
    "putaway_from_bin",
)
_QUANTITY_FEATURES = (
    "qty_in",
    "qty_out",
    "allocation_qty",
    "pick_without_allocation_qty",
)


def _d(value: Decimal) -> Decimal:
    return value.quantize(_SCALE)


def _feature_values(vector: FeatureVector, names: Sequence[str]) -> dict[str, int | str]:
    return {name: vector.features[name] for name in names if name in vector.features}


def _result(
    *,
    vector: FeatureVector,
    family: DetectorFamily,
    archetype_family: str,
    reason_code: EvidenceReason,
    artifact_id: str,
    score: Decimal,
    threshold: Decimal,
    components: Mapping[str, Decimal],
    score_basis: BaselineScore | None,
    context_level: str,
) -> DetectorResult:
    return DetectorResult(
        family=family,
        archetype_family=archetype_family,
        reason_code=reason_code,
        artifact_id=artifact_id,
        gtin=vector.gtin,
        location_key=vector.location_key,
        lot_id=vector.lot_id,
        zone_key=vector.zone_key,
        feature_window_ids=(vector.feature_window_id,),
        feature_versions=(vector.feature_version,),
        feature_values=dict(vector.features),
        context={},
        context_level=context_level,
        shrinkage=_d(score_basis.shrinkage if score_basis is not None else Decimal("0")),
        effective_sample=_d(
            score_basis.effective_sample if score_basis is not None else Decimal("0")
        ),
        baseline_value=_d(score_basis.baseline_value if score_basis is not None else Decimal("0")),
        variance_floor=_d(score_basis.variance_floor if score_basis is not None else Decimal("0")),
        score=_d(score),
        threshold=_d(threshold),
        score_components={key: _d(value) for key, value in components.items()},
        calibrated_probability=None,
        event_ids=(_anchor_event(vector),),
        evidence_window_start=vector.window_start,
        evidence_window_end=vector.window_end,
        state_revision=vector.state_revision,
        state_hash=vector.state_hash,
        policy_version=DETECTOR_POLICY_VERSION,
        feature_schema_version="features.v2",
    )


def _anchor_event(vector: FeatureVector) -> UUID:
    if vector.event_ids:
        return vector.event_ids[-1]
    raise ValueError("a detector result requires at least one feature-window event")


def detect_residual_z(
    vectors: Sequence[FeatureVector],
    *,
    baseline: BaselineArtifact,
    threshold: Decimal,
) -> tuple[DetectorResult, ...]:
    results: list[DetectorResult] = []
    for vector in vectors:
        best: BaselineScore | None = None
        for feature in (*_COUNT_FEATURES, *_QUANTITY_FEATURES):
            score = baseline.score(vector, feature)
            if score is None:
                continue
            if best is None or abs(score.z) > abs(best.z):
                best = score
        if best is None or abs(best.z) < threshold:
            continue
        archetype = "recurring_shrink" if best.feature in _COUNT_FEATURES else "quantity_mismatch"
        reason = (
            EvidenceReason.RECURRING_SHRINK
            if best.feature in _COUNT_FEATURES
            else EvidenceReason.QUANTITY_MISMATCH
        )
        results.append(
            _result(
                vector=vector,
                family=DetectorFamily.RESIDUAL_Z,
                archetype_family=archetype,
                reason_code=reason,
                artifact_id=baseline.artifact_id,
                score=best.z,
                threshold=threshold,
                components=best.canonical_components(),
                score_basis=best,
                context_level=best.level.value,
            )
        )
    results.sort(key=lambda row: (row.evidence_window_start, row.gtin, row.location_key))
    return tuple(results)


def detect_poisson_residual(
    vectors: Sequence[FeatureVector],
    *,
    baseline: BaselineArtifact,
    threshold: Decimal,
) -> tuple[DetectorResult, ...]:
    results: list[DetectorResult] = []
    for vector in vectors:
        best_feature = ""
        best_z = Decimal("0")
        best_score: BaselineScore | None = None
        best_components: dict[str, Decimal] = {}
        for feature in _COUNT_FEATURES:
            score = baseline.score(vector, feature)
            if score is None:
                continue
            observed = score.observed
            mean = max(score.baseline_value, Decimal("0"))
            sd = Decimal(str(math.sqrt(float(max(mean, Decimal("1"))))))
            z = (observed - mean) / sd if sd > 0 else Decimal("0")
            if abs(z) > abs(best_z):
                best_feature = feature
                best_z = z
                best_score = score
                best_components = {
                    "observed": observed,
                    "expected": mean,
                    "poisson_sd": sd,
                    "z": z,
                }
        if best_score is None or abs(best_z) < threshold:
            continue
        components: dict[str, Decimal] = {
            "feature_index": Decimal(str(_COUNT_FEATURES.index(best_feature))),
        }
        components.update(best_components)
        results.append(
            _result(
                vector=vector,
                family=DetectorFamily.POISSON_RESIDUAL,
                archetype_family="recurring_shrink",
                reason_code=EvidenceReason.RECURRING_SHRINK,
                artifact_id=baseline.artifact_id,
                score=best_z,
                threshold=threshold,
                components=components,
                score_basis=best_score,
                context_level=best_score.level.value,
            )
        )
    results.sort(key=lambda row: (row.evidence_window_start, row.gtin, row.location_key))
    return tuple(results)


def detect_dwell_sequence(
    vectors: Sequence[FeatureVector],
    *,
    baseline: BaselineArtifact,
    threshold: Decimal,
) -> tuple[DetectorResult, ...]:
    results: list[DetectorResult] = []
    features = ("max_gap_minutes", "time_since_last_scan_minutes", "putaway_from_bin")
    for vector in vectors:
        best: BaselineScore | None = None
        for feature in features:
            score = baseline.score(vector, feature)
            if score is None:
                continue
            if best is None or abs(score.z) > abs(best.z):
                best = score
        if best is None or abs(best.z) < threshold:
            continue
        results.append(
            _result(
                vector=vector,
                family=DetectorFamily.DWELL_SEQUENCE,
                archetype_family="wrong_location",
                reason_code=EvidenceReason.WRONG_LOCATION,
                artifact_id=baseline.artifact_id,
                score=best.z,
                threshold=threshold,
                components=best.canonical_components(),
                score_basis=best,
                context_level=best.level.value,
            )
        )
    results.sort(key=lambda row: (row.evidence_window_start, row.gtin, row.location_key))
    return tuple(results)


def signal_metadata(
    vector: FeatureVector,
    *,
    family: DetectorFamily,
    artifact_id: str,
    score: Decimal,
    threshold: Decimal,
    components: Mapping[str, Decimal],
) -> DetectorResult:
    """Build a signal result without a baseline score (used by graph/missingness tests)."""
    return _result(
        vector=vector,
        family=family,
        archetype_family="quantity_mismatch",
        reason_code=EvidenceReason.QUANTITY_MISMATCH,
        artifact_id=artifact_id,
        score=score,
        threshold=threshold,
        components=components,
        score_basis=None,
        context_level="signal",
    )


def finite_score(value: Decimal) -> bool:
    return value.is_finite() and abs(value) < Decimal("1000000")


def window_identity(vector: FeatureVector) -> tuple[UUID, int, datetime, datetime]:
    return (
        vector.feature_window_id,
        vector.feature_version,
        vector.window_start,
        vector.window_end,
    )


__all__ = [
    "detect_dwell_sequence",
    "detect_poisson_residual",
    "detect_residual_z",
    "finite_score",
    "signal_metadata",
    "window_identity",
]
