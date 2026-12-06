"""Stage 2 detector zoo (DET4-DET7, DET10).

Isolation Forest, robust covariance (MCD), Local Outlier Factor and an optional deterministic
V-detector. Models are fitted on injection-free self-split vectors and scored only on
candidate windows. Artifacts are described by deterministic parameters and the training
manifest hash; no executable or pickle artifact is loaded. Every score is finite and
quantized before thresholds and evidence.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import numpy as np
from sklearn.covariance import MinCovDet
from sklearn.ensemble import IsolationForest
from sklearn.neighbors import LocalOutlierFactor
from sklearn.preprocessing import StandardScaler

from immune.detectors.features import feature_matrix
from immune.domain.cases import EvidenceReason
from immune.domain.detection import (
    DetectorFamily,
    DetectorResult,
    FeatureVector,
    canonical_hash,
)

_SCALE = Decimal("0.000001")
STAGE2_FEATURES: tuple[str, ...] = (
    "event_count",
    "qty_in",
    "qty_out",
    "allocation_qty",
    "max_gap_minutes",
    "overdue_obligations",
    "temp_breaches",
    "duplicate_serial",
    "putaway_from_bin",
    "pick_without_allocation_qty",
    "rolling_24h_event_count",
    "source_health_penalty",
    "negative_available",
)


def _d(value: Decimal) -> Decimal:
    return value.quantize(_SCALE)


def _prepare(
    train: Sequence[FeatureVector], test: Sequence[FeatureVector]
) -> tuple[np.ndarray, np.ndarray, tuple[str, ...]]:
    names = tuple(
        name
        for name in STAGE2_FEATURES
        if any(name in vector.features for vector in (*train, *test))
    )
    if len(names) < 2:
        raise ValueError("Stage 2 requires at least two numeric features")
    train_matrix = np.asarray(feature_matrix(train, names), dtype=float)
    test_matrix = np.asarray(feature_matrix(test, names), dtype=float)
    return train_matrix, test_matrix, names


def _param(value: Any) -> Any:
    if isinstance(value, float):
        return f"{value:.9f}"
    if isinstance(value, dict):
        return {str(key): _param(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_param(item) for item in value]
    return value


def _model_artifact_id(
    family: DetectorFamily,
    *,
    params: Mapping[str, Any],
    training_manifest_hash: str,
    feature_schema_hash: str,
) -> str:
    return canonical_hash(
        {
            "family": family.value,
            "params": {str(key): _param(value) for key, value in sorted(params.items())},
            "training_manifest_hash": training_manifest_hash,
            "feature_schema_hash": feature_schema_hash,
        }
    )


def _result(
    *,
    vector: FeatureVector,
    family: DetectorFamily,
    artifact_id: str,
    score: Decimal,
    threshold: Decimal,
    components: Mapping[str, Decimal],
) -> DetectorResult:
    if not vector.event_ids:
        raise ValueError("stage 2 vector has no event IDs")
    return DetectorResult(
        family=family,
        archetype_family="recurring_shrink",
        reason_code=EvidenceReason.RECURRING_SHRINK,
        artifact_id=artifact_id,
        gtin=vector.gtin,
        location_key=vector.location_key,
        lot_id=vector.lot_id,
        zone_key=vector.zone_key,
        feature_window_ids=(vector.feature_window_id,),
        feature_versions=(vector.feature_version,),
        feature_values=dict(vector.features),
        context={},
        context_level="stage2",
        shrinkage=Decimal("0"),
        effective_sample=Decimal(len(vector.features)),
        baseline_value=Decimal("0"),
        variance_floor=Decimal("0"),
        score=_d(score),
        threshold=_d(threshold),
        score_components={key: _d(value) for key, value in components.items()},
        calibrated_probability=None,
        event_ids=(vector.event_ids[-1],),
        evidence_window_start=vector.window_start,
        evidence_window_end=vector.window_end,
        state_revision=vector.state_revision,
        state_hash=vector.state_hash,
        feature_schema_version="features.v2",
    )


def _quantile(values: np.ndarray, q: float) -> float:
    if values.size == 0:
        return 0.0
    return float(np.quantile(values, q))


def detect_isolation_forest(
    train: Sequence[FeatureVector],
    test: Sequence[FeatureVector],
    *,
    max_trees: int,
    seed: int,
    training_manifest_hash: str,
    feature_schema_hash: str,
    threshold_quantile: float = 0.99,
) -> tuple[DetectorResult, ...]:
    if len(train) < 10:
        return ()
    train_matrix, test_matrix, names = _prepare(train, test)
    scaler = StandardScaler().fit(train_matrix)
    scaled_train = scaler.transform(train_matrix)
    scaled_test = scaler.transform(test_matrix)
    model = IsolationForest(
        n_estimators=max_trees,
        max_samples=min(256, len(train)),
        contamination="auto",
        random_state=seed,
        n_jobs=1,
    ).fit(scaled_train)
    train_scores = -model.score_samples(scaled_train)
    threshold = _quantile(train_scores, threshold_quantile)
    artifact = _model_artifact_id(
        DetectorFamily.ISOLATION_FOREST,
        params={
            "max_trees": max_trees,
            "seed": seed,
            "features": list(names),
            "threshold_quantile": threshold_quantile,
            "threshold": round(threshold, 9),
        },
        training_manifest_hash=training_manifest_hash,
        feature_schema_hash=feature_schema_hash,
    )
    test_scores = -model.score_samples(scaled_test)
    results: list[DetectorResult] = []
    for vector, score in zip(test, test_scores, strict=True):
        value = Decimal(str(float(score)))
        if value < Decimal(str(threshold)):
            continue
        results.append(
            _result(
                vector=vector,
                family=DetectorFamily.ISOLATION_FOREST,
                artifact_id=artifact,
                score=value,
                threshold=Decimal(str(threshold)),
                components={
                    "forest_score": value,
                    "threshold": Decimal(str(threshold)),
                    "training_samples": Decimal(len(train)),
                    "features": Decimal(len(names)),
                },
            )
        )
    results.sort(key=lambda row: (row.evidence_window_start, row.gtin, row.location_key))
    return tuple(results)


def detect_mcd(
    train: Sequence[FeatureVector],
    test: Sequence[FeatureVector],
    *,
    min_support: int,
    seed: int,
    training_manifest_hash: str,
    feature_schema_hash: str,
    threshold_quantile: float = 0.99,
) -> tuple[DetectorResult, ...]:
    if len(train) < max(min_support, 10):
        return ()
    train_matrix, test_matrix, names = _prepare(train, test)
    scaler = StandardScaler().fit(train_matrix)
    scaled_train = scaler.transform(train_matrix)
    scaled_test = scaler.transform(test_matrix)
    try:
        model = MinCovDet(random_state=seed, support_fraction=None).fit(scaled_train)
    except (ValueError, np.linalg.LinAlgError):
        return ()
    train_scores = model.mahalanobis(scaled_train)
    threshold = _quantile(train_scores, threshold_quantile)
    artifact = _model_artifact_id(
        DetectorFamily.MCD,
        params={
            "min_support": min_support,
            "seed": seed,
            "features": list(names),
            "threshold_quantile": threshold_quantile,
            "threshold": round(threshold, 9),
        },
        training_manifest_hash=training_manifest_hash,
        feature_schema_hash=feature_schema_hash,
    )
    test_scores = model.mahalanobis(scaled_test)
    results: list[DetectorResult] = []
    for vector, score in zip(test, test_scores, strict=True):
        value = Decimal(str(float(score)))
        if value < Decimal(str(threshold)):
            continue
        results.append(
            _result(
                vector=vector,
                family=DetectorFamily.MCD,
                artifact_id=artifact,
                score=value,
                threshold=Decimal(str(threshold)),
                components={
                    "mahalanobis": value,
                    "threshold": Decimal(str(threshold)),
                    "training_samples": Decimal(len(train)),
                    "features": Decimal(len(names)),
                },
            )
        )
    results.sort(key=lambda row: (row.evidence_window_start, row.gtin, row.location_key))
    return tuple(results)


def detect_lof(
    train: Sequence[FeatureVector],
    test: Sequence[FeatureVector],
    *,
    min_support: int,
    seed: int,
    training_manifest_hash: str,
    feature_schema_hash: str,
    threshold_quantile: float = 0.99,
) -> tuple[DetectorResult, ...]:
    if len(train) < max(min_support, 10):
        return ()
    train_matrix, test_matrix, names = _prepare(train, test)
    scaler = StandardScaler().fit(train_matrix)
    scaled_train = scaler.transform(train_matrix)
    scaled_test = scaler.transform(test_matrix)
    neighbours = min(20, max(2, len(train) - 1))
    model = LocalOutlierFactor(n_neighbors=neighbours, novelty=True).fit(scaled_train)
    train_scores = -model.score_samples(scaled_train)
    threshold = _quantile(train_scores, threshold_quantile)
    artifact = _model_artifact_id(
        DetectorFamily.LOF,
        params={
            "min_support": min_support,
            "seed": seed,
            "neighbours": neighbours,
            "features": list(names),
            "threshold_quantile": threshold_quantile,
            "threshold": round(threshold, 9),
        },
        training_manifest_hash=training_manifest_hash,
        feature_schema_hash=feature_schema_hash,
    )
    test_scores = -model.score_samples(scaled_test)
    results: list[DetectorResult] = []
    for vector, score in zip(test, test_scores, strict=True):
        value = Decimal(str(float(score)))
        if value < Decimal(str(threshold)):
            continue
        results.append(
            _result(
                vector=vector,
                family=DetectorFamily.LOF,
                artifact_id=artifact,
                score=value,
                threshold=Decimal(str(threshold)),
                components={
                    "lof_score": value,
                    "threshold": Decimal(str(threshold)),
                    "training_samples": Decimal(len(train)),
                    "features": Decimal(len(names)),
                },
            )
        )
    results.sort(key=lambda row: (row.evidence_window_start, row.gtin, row.location_key))
    return tuple(results)


@dataclass(frozen=True, slots=True)
class VDetectorModel:
    names: tuple[str, ...]
    minimum: tuple[float, ...]
    maximum: tuple[float, ...]
    centres: tuple[tuple[float, ...], ...]
    radii: tuple[float, ...]
    artifact_id: str

    def score(self, row: Sequence[float]) -> float:
        if not self.centres:
            return 0.0
        normalized = [
            (value - low) / (high - low) if high > low else 0.0
            for value, low, high in zip(row, self.minimum, self.maximum, strict=True)
        ]
        best = math.inf
        for centre, radius in zip(self.centres, self.radii, strict=True):
            distance = math.sqrt(
                sum((left - right) ** 2 for left, right in zip(normalized, centre, strict=True))
            )
            best = min(best, distance / radius if radius > 0 else math.inf)
        if not math.isfinite(best):
            return 0.0
        return max(0.0, 1.0 - best)


def fit_v_detector(
    train: Sequence[FeatureVector],
    *,
    repertoire_cap: int,
    dimensions: int,
    seed: int,
    training_manifest_hash: str,
    feature_schema_hash: str,
) -> VDetectorModel:
    if not train:
        raise ValueError("V-detector requires training vectors")
    names = tuple(
        name for name in STAGE2_FEATURES if any(name in vector.features for vector in train)
    )[:dimensions]
    if len(names) < 2:
        raise ValueError("V-detector requires at least two dimensions")
    matrix = np.asarray(feature_matrix(train, names), dtype=float)
    minimum = tuple(float(value) for value in matrix.min(axis=0))
    maximum = tuple(float(value) for value in matrix.max(axis=0))
    normalized = np.asarray(
        [
            [
                (value - low) / (high - low) if high > low else 0.0
                for value, low, high in zip(row, minimum, maximum, strict=True)
            ]
            for row in matrix
        ],
        dtype=float,
    )
    order = sorted(
        range(len(train)),
        key=lambda index: (
            train[index].feature_hash(),
            train[index].feature_window_id,
        ),
    )
    centres: list[tuple[float, ...]] = []
    radii: list[float] = []
    for index in order:
        if len(centres) >= repertoire_cap:
            break
        candidate = tuple(float(value) for value in normalized[index])
        distances = sorted(
            float(np.linalg.norm(normalized[index] - other))
            for other in normalized
            if not np.array_equal(normalized[index], other)
        )
        if not distances:
            continue
        radius = max(0.01, 0.5 * float(np.median(distances[: min(5, len(distances))])))
        if any(
            math.dist(candidate, centre) < radius
            for centre, existing_radius in zip(centres, radii, strict=True)
            if existing_radius > 0
        ):
            continue
        centres.append(candidate)
        radii.append(radius)
    artifact = _model_artifact_id(
        DetectorFamily.V_DETECTOR,
        params={
            "seed": seed,
            "dimensions": dimensions,
            "repertoire_cap": repertoire_cap,
            "repertoire": len(centres),
            "features": list(names),
        },
        training_manifest_hash=training_manifest_hash,
        feature_schema_hash=feature_schema_hash,
    )
    return VDetectorModel(
        names=names,
        minimum=minimum,
        maximum=maximum,
        centres=tuple(centres),
        radii=tuple(radii),
        artifact_id=artifact,
    )


def detect_v_detector(
    model: VDetectorModel, test: Sequence[FeatureVector]
) -> tuple[DetectorResult, ...]:
    results: list[DetectorResult] = []
    for vector in test:
        row = [float(Decimal(str(vector.features.get(name, 0)))) for name in model.names]
        score = model.score(row)
        if score <= 0:
            continue
        results.append(
            _result(
                vector=vector,
                family=DetectorFamily.V_DETECTOR,
                artifact_id=model.artifact_id,
                score=Decimal(str(score)),
                threshold=Decimal("0.000000"),
                components={
                    "v_score": Decimal(str(score)),
                    "repertoire": Decimal(len(model.centres)),
                },
            )
        )
    results.sort(key=lambda row: (row.evidence_window_start, row.gtin, row.location_key))
    return tuple(results)


__all__ = [
    "STAGE2_FEATURES",
    "VDetectorModel",
    "detect_isolation_forest",
    "detect_lof",
    "detect_mcd",
    "detect_v_detector",
    "fit_v_detector",
]
