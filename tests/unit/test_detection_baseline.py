from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from immune.detectors.baseline import BaselineArtifact, fit_baseline
from immune.domain.detection import (
    BaselineConfig,
    FeatureVector,
    feature_schema_hash,
)

pytestmark = [pytest.mark.unit, pytest.mark.detection]

START = datetime(2026, 3, 1, 0, 0, tzinfo=UTC)
RUN = "run-baseline-a"


def _vector(
    index: int,
    *,
    gtin: str | None = None,
    location: str = "BIN-A-01",
    zone: str = "ZONE-A",
    family: str = "family-a",
    event_count: int = 2,
    qty_in: str = "4.000",
    qty_out: str = "1.000",
    max_gap: str = "5.000",
) -> FeatureVector:
    return FeatureVector(
        feature_window_id=uuid4(),
        run_id=RUN,
        entity_key=f"{gtin or '01234567890123'}|{location}",
        gtin=gtin or "01234567890123",
        location_key=location,
        zone_key=zone,
        lot_id="LOT-1",
        sku_family=family,
        abc_class="A",
        window_type="hourly",
        window_start=START + timedelta(hours=index),
        window_end=START + timedelta(hours=index + 1),
        feature_version=2,
        state_revision=index,
        state_hash="a" * 64,
        features={
            "event_count": event_count,
            "qty_in": qty_in,
            "qty_out": qty_out,
            "allocation_qty": "0.500",
            "max_gap_minutes": max_gap,
            "overdue_obligations": 0,
            "duplicate_serial": 0,
            "temp_breaches": 0,
        },
        event_ids=(uuid4(),),
    )


def _training() -> list[FeatureVector]:
    vectors: list[FeatureVector] = []
    for index in range(80):
        vectors.append(
            _vector(
                index,
                gtin="01234567890123" if index % 2 == 0 else "02345678901234",
                location="BIN-A-01" if index % 2 == 0 else "BIN-A-02",
                zone="ZONE-A" if index % 2 == 0 else "ZONE-B",
                family="family-a",
                event_count=2 + index % 4,
                qty_in=f"{4 + index % 5:.3f}",
                qty_out=f"{1 + index % 3:.3f}",
                max_gap=f"{5 + index % 7:.3f}",
            )
        )
    return vectors


def _fit(vectors: list[FeatureVector]) -> BaselineArtifact:
    return fit_baseline(
        vectors,
        config=BaselineConfig(),
        training_manifest_hash="b" * 64,
        training_split="self",
        code_version="test",
        dependency_lock_hash="c" * 64,
        feature_schema_hash=feature_schema_hash(),
    )


def test_baseline_fits_both_models_with_shrinkage_and_effective_sample() -> None:
    artifact = _fit(_training())
    assert artifact.parameters["global"]
    count = artifact.parameter(_vector(0), "event_count")
    assert count is not None
    assert count.model == "gamma_poisson"
    assert count.shrinkage >= 0
    assert count.effective_sample > 0
    quantity = artifact.parameter(_vector(0), "qty_in")
    assert quantity is not None
    assert quantity.model == "normal_normal"
    assert quantity.baseline_mean >= 0
    assert artifact.floors["event_count"].sigma_floor > 0


def test_sparse_zero_mad_cell_never_produces_an_infinite_score() -> None:
    training = [
        _vector(index, event_count=0, qty_in="0.000", max_gap="0.000") for index in range(20)
    ]
    artifact = _fit(training)
    outlier = _vector(99, event_count=200, qty_in="999.000", max_gap="999.000")
    scores = [artifact.score(outlier, name) for name in ("event_count", "qty_in")]
    assert all(score is not None for score in scores)
    assert all(score.z.is_finite() for score in scores if score is not None)
    assert any(abs(score.z) > 0 for score in scores if score is not None)


def test_artifact_hash_is_deterministic_and_round_trips() -> None:
    training = _training()
    first = _fit(training)
    second = _fit(training)
    assert first.artifact_id == second.artifact_id
    import hashlib

    assert hashlib.sha256(first.to_bytes()).hexdigest() == first.artifact_id
    raw = json.loads(first.to_bytes())
    loaded = BaselineArtifact.from_mapping(raw)
    assert loaded.artifact_id == first.artifact_id
    assert loaded.canonical_params() == first.canonical_params()


def test_artifact_hash_mismatch_fails_closed() -> None:
    raw = json.loads(_fit(_training()).to_bytes())
    raw["artifact_id"] = "0" * 64
    with pytest.raises(ValueError, match="hash mismatch"):
        BaselineArtifact.from_mapping(raw)


def test_score_components_are_finite_decimal_strings() -> None:
    artifact = _fit(_training())
    score = artifact.score(_vector(0), "max_gap_minutes")
    assert score is not None
    components = score.canonical_components()
    assert set(components) >= {"observed", "expected", "log_residual", "sigma_floor", "z"}
    assert all(isinstance(value, Decimal) and value.is_finite() for value in components.values())
