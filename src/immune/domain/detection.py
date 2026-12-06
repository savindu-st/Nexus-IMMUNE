"""Phase 4 detection domain values (architecture §6).

Pure types shared by the detectors, the application service, the registry and the
evaluation harness. No YAML, no database, no adapter, no truth. Every hashed record uses
integers or decimal strings; floats are rejected at the boundary. Detector code imports
only this module (and third-party libraries); the evaluation harness is the only place
that joins detector outputs to truth labels.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid5

import rfc8785

from immune.domain.cases import EvidenceReason
from immune.domain.ids import (
    GTIN_PATTERN,
    LOCATION_ID_PATTERN,
    LOT_ID_PATTERN,
    validate_run_id,
)
from immune.domain.time import ensure_utc, format_utc

DETECTOR_POLICY_VERSION = "detector.phase4.v1"
FEATURE_SCHEMA_VERSION = "features.v2"
SCALE = Decimal("0.000001")
DEAD_ZERO = Decimal("0")
_DECIMAL_PATTERN = re.compile(r"^-?[0-9]+(?:\.[0-9]{1,12})?$")

DETECTION_NAMESPACE = uuid5(UUID("6f9619ff-8b86-d011-b42d-00c04fc964ff"), "detection")
DETECTION_ALARM_NAMESPACE = uuid5(DETECTION_NAMESPACE, "alarm")


class DetectorFamily(StrEnum):
    """Enumerated detector families. The V detector is optional and disabled by default."""

    INNATE = "innate"
    RESIDUAL_Z = "residual_z"
    POISSON_RESIDUAL = "poisson_residual"
    ISOLATION_FOREST = "isolation_forest"
    MCD = "mcd"
    LOF = "lof"
    DWELL_SEQUENCE = "dwell_sequence"
    V_DETECTOR = "v_detector"


class ModelContext(StrEnum):
    """Baseline context hierarchy, parent before child."""

    SKU_LOCATION = "sku_location"
    SKU = "sku"
    FAMILY_ZONE = "family_zone"
    FAMILY = "family"
    ZONE = "zone"
    GLOBAL = "global"


CONTEXT_ORDER: tuple[ModelContext, ...] = (
    ModelContext.GLOBAL,
    ModelContext.ZONE,
    ModelContext.FAMILY,
    ModelContext.FAMILY_ZONE,
    ModelContext.SKU,
    ModelContext.SKU_LOCATION,
)

FEATURE_CONTEXTS: Mapping[ModelContext, str] = {
    ModelContext.SKU_LOCATION: "sku_location",
    ModelContext.SKU: "sku",
    ModelContext.FAMILY_ZONE: "family_zone",
    ModelContext.FAMILY: "family",
    ModelContext.ZONE: "zone",
    ModelContext.GLOBAL: "global",
}


class CalibrationMethod(StrEnum):
    PLATT = "platt"
    ISOTONIC = "isotonic"
    NONE = "none"


class FeatureKind(StrEnum):
    COUNT = "count"
    DECIMAL = "decimal"


@dataclass(frozen=True, slots=True)
class FeatureSpec:
    name: str
    kind: FeatureKind
    description: str

    def canonical_dict(self) -> dict[str, str]:
        return {"name": self.name, "kind": self.kind.value, "description": self.description}


#: The versioned Phase 4 feature schema. Names are stable; changing one requires a new
#: ``feature schema version`` and an artifact rebuild.
FEATURES_V2: tuple[FeatureSpec, ...] = (
    FeatureSpec("event_count", FeatureKind.COUNT, "data events in the window"),
    FeatureSpec("observed_events", FeatureKind.COUNT, "observed scan events in the window"),
    FeatureSpec("expected_events", FeatureKind.COUNT, "expected scan events for the window"),
    FeatureSpec("qty_in", FeatureKind.DECIMAL, "quantity received/put away into the entity"),
    FeatureSpec("qty_out", FeatureKind.DECIMAL, "quantity picked/moved out of the entity"),
    FeatureSpec("allocation_qty", FeatureKind.DECIMAL, "quantity allocated in the window"),
    FeatureSpec("open_obligations", FeatureKind.COUNT, "open obligations at window end"),
    FeatureSpec("overdue_obligations", FeatureKind.COUNT, "overdue obligations at window end"),
    FeatureSpec("negative_available", FeatureKind.COUNT, "available below zero indicator"),
    FeatureSpec("duplicate_serial", FeatureKind.COUNT, "duplicate serial occurrences"),
    FeatureSpec("max_gap_minutes", FeatureKind.DECIMAL, "largest gap between entity scans"),
    FeatureSpec("time_since_last_scan_minutes", FeatureKind.DECIMAL, "age at window end"),
    FeatureSpec("dwell_p50_minutes", FeatureKind.DECIMAL, "median receipt-to-putaway dwell"),
    FeatureSpec("temp_max_c", FeatureKind.DECIMAL, "maximum temperature reading"),
    FeatureSpec("temp_breaches", FeatureKind.COUNT, "temperature threshold breaches"),
    FeatureSpec("graph_degree", FeatureKind.COUNT, "observed destination degree for the SKU"),
    FeatureSpec("zone_degree", FeatureKind.COUNT, "distinct locations seen in the zone"),
    FeatureSpec("source_health_penalty", FeatureKind.COUNT, "dead/slow source indicator"),
    FeatureSpec("confidence", FeatureKind.DECIMAL, "twin belief confidence"),
    FeatureSpec("coverage", FeatureKind.DECIMAL, "confidence coverage component"),
    FeatureSpec("staleness", FeatureKind.DECIMAL, "confidence staleness component"),
    FeatureSpec("integrity", FeatureKind.DECIMAL, "confidence integrity component"),
    FeatureSpec("lot_count", FeatureKind.COUNT, "distinct lots for the entity"),
    FeatureSpec("serial_count", FeatureKind.COUNT, "distinct serials for the entity"),
    FeatureSpec("expiry_min_days", FeatureKind.DECIMAL, "minimum remaining shelf life"),
    FeatureSpec("task_count", FeatureKind.COUNT, "task references observed"),
    FeatureSpec("data_gap", FeatureKind.COUNT, "source data-gap indicator"),
    FeatureSpec("shift", FeatureKind.COUNT, "calendar shift (0 night, 1 day, 2 evening)"),
    FeatureSpec("day_type", FeatureKind.COUNT, "calendar day type (0 weekday, 1 weekend)"),
    FeatureSpec("hour", FeatureKind.COUNT, "UTC hour"),
    FeatureSpec("day_of_week", FeatureKind.COUNT, "UTC day of week (Monday=0)"),
    FeatureSpec("abc_class", FeatureKind.COUNT, "ABC class encoded A=0, B=1, C=2"),
    FeatureSpec("putaway_from_bin", FeatureKind.COUNT, "putaway whose source is not a dock"),
    FeatureSpec("pick_without_allocation_qty", FeatureKind.DECIMAL, "pick qty without allocation"),
    FeatureSpec("rolling_24h_event_count", FeatureKind.COUNT, "trailing 24-hour event count"),
    FeatureSpec("rolling_7d_event_count", FeatureKind.COUNT, "trailing 7-day event count"),
    FeatureSpec("is_last_window", FeatureKind.COUNT, "entity's final finalized window indicator"),
    FeatureSpec("transition.known", FeatureKind.COUNT, "observed event transitions"),
    FeatureSpec("transition.unknown", FeatureKind.COUNT, "unseen event transitions"),
)

FEATURE_KINDS: Mapping[str, FeatureKind] = {spec.name: spec.kind for spec in FEATURES_V2}


def _canonical_bytes(value: Any) -> bytes:
    return rfc8785.dumps(value)


def canonical_hash(value: Any) -> str:
    """SHA-256 over RFC 8785 canonical JSON. Used for schemas and artifacts."""
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def feature_schema_hash() -> str:
    return canonical_hash(
        {
            "version": FEATURE_SCHEMA_VERSION,
            "features": [spec.canonical_dict() for spec in FEATURES_V2],
        }
    )


def validate_feature_name(name: str) -> str:
    if name in FEATURE_KINDS:
        return name
    if name.startswith("count.") and len(name) > 6:
        return name
    if name.startswith("transition.") and len(name) > 11:
        return name
    raise ValueError(f"unknown feature: {name!r}")


def _decimal(value: object, *, name: str) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{name} must be a decimal string") from exc
    if not parsed.is_finite():
        raise ValueError(f"{name} must be finite")
    return parsed


def _quantized(value: object, *, name: str) -> Decimal:
    return _decimal(value, name=name).quantize(SCALE)


def _decimal_string(value: Decimal) -> str:
    return f"{value.quantize(SCALE):.6f}"


def _probability(value: object, *, name: str) -> Decimal:
    parsed = _decimal(value, name=name)
    if parsed < DEAD_ZERO or parsed > Decimal("1"):
        raise ValueError(f"{name} must be in [0, 1]")
    return parsed.quantize(SCALE)


def _validate_hex(value: str, *, name: str) -> str:
    if len(value) != 64 or any(character not in "0123456789abcdef" for character in value):
        raise ValueError(f"{name} must be 64 lowercase hex characters")
    return value


def _text(raw: object, *, name: str) -> str:
    if not isinstance(raw, str) or not raw:
        raise ValueError(f"{name} must be a non-empty string")
    return raw


def _int(raw: object, *, name: str, minimum: int = 0) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ValueError(f"{name} must be an integer")
    if raw < minimum:
        raise ValueError(f"{name} must be >= {minimum}")
    return raw


def _bool(raw: object, *, name: str) -> bool:
    if not isinstance(raw, bool):
        raise ValueError(f"{name} must be a boolean")
    return raw


def _string_mapping(raw: object, *, name: str) -> dict[str, str]:
    if not isinstance(raw, Mapping):
        raise ValueError(f"{name} must be a mapping")
    cleaned: dict[str, str] = {}
    for key, value in raw.items():
        cleaned[_text(key, name=name)] = _text(value, name=name)
    return dict(sorted(cleaned.items()))


def detection_alarm_id_for(
    run_id: str,
    family: DetectorFamily,
    entity_key: str,
    window_end: datetime,
    reason_code: str,
) -> UUID:
    validate_run_id(run_id)
    return uuid5(
        DETECTION_ALARM_NAMESPACE,
        f"{run_id}:{family.value}:{entity_key}:{format_utc(ensure_utc(window_end))}:{reason_code}",
    )


@dataclass(frozen=True, slots=True)
class FeatureVector:
    """One finalized, truth-free feature row for a single entity and window."""

    feature_window_id: UUID
    run_id: str
    entity_key: str
    gtin: str
    location_key: str
    zone_key: str
    lot_id: str | None
    sku_family: str
    abc_class: str
    window_type: str
    window_start: datetime
    window_end: datetime
    feature_version: int
    state_revision: int
    state_hash: str
    features: Mapping[str, int | str]
    canonical_key: str = ""
    event_ids: tuple[UUID, ...] = ()

    def __post_init__(self) -> None:
        validate_run_id(self.run_id)
        if not re.fullmatch(GTIN_PATTERN, self.gtin):
            raise ValueError(f"invalid gtin: {self.gtin!r}")
        if not re.fullmatch(LOCATION_ID_PATTERN, self.location_key):
            raise ValueError(f"invalid location: {self.location_key!r}")
        if self.lot_id is not None and not re.fullmatch(LOT_ID_PATTERN, self.lot_id):
            raise ValueError(f"invalid lot_id: {self.lot_id!r}")
        if self.window_end < self.window_start:
            raise ValueError("window_end must not precede window_start")
        if self.feature_version < 1:
            raise ValueError("feature_version must be >= 1")
        if not self.entity_key:
            raise ValueError("entity_key is required")
        _validate_hex(self.state_hash, name="state_hash")
        cleaned: dict[str, int | str] = {}
        for feature_name, feature_value in self.features.items():
            validate_feature_name(feature_name)
            if isinstance(feature_value, bool) or not isinstance(feature_value, (int, str)):
                raise ValueError(f"feature {feature_name} must be an integer or decimal string")
            if isinstance(feature_value, str):
                cleaned[feature_name] = _decimal_string(_decimal(feature_value, name=feature_name))
            else:
                if feature_value < 0:
                    raise ValueError(f"feature {feature_name} must be non-negative")
                cleaned[feature_name] = feature_value
        object.__setattr__(self, "features", dict(sorted(cleaned.items())))

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "feature_schema_version": FEATURE_SCHEMA_VERSION,
            "feature_window_id": str(self.feature_window_id),
            "run_id": self.run_id,
            "entity_key": self.entity_key,
            "gtin": self.gtin,
            "location_key": self.location_key,
            "zone_key": self.zone_key,
            "lot_id": self.lot_id,
            "sku_family": self.sku_family,
            "abc_class": self.abc_class,
            "window_type": self.window_type,
            "window_start": format_utc(self.window_start),
            "window_end": format_utc(self.window_end),
            "feature_version": self.feature_version,
            "state_revision": self.state_revision,
            "state_hash": self.state_hash,
            "features": dict(self.features),
            "canonical_key": self.canonical_key,
            "event_ids": [str(value) for value in self.event_ids],
        }

    def feature_hash(self) -> str:
        return canonical_hash(self.canonical_dict())

    @property
    def feature_values(self) -> Mapping[str, int | str]:
        return self.features


@dataclass(frozen=True, slots=True)
class DetectorResult:
    """A pure detector output. The alarm factory wraps it; truth is never a field."""

    family: DetectorFamily
    archetype_family: str
    reason_code: EvidenceReason
    artifact_id: str
    gtin: str
    location_key: str
    lot_id: str | None
    zone_key: str | None
    feature_window_ids: tuple[UUID, ...]
    feature_versions: tuple[int, ...]
    feature_values: Mapping[str, int | str]
    context: Mapping[str, str]
    context_level: str
    shrinkage: Decimal
    effective_sample: Decimal
    baseline_value: Decimal
    variance_floor: Decimal
    score: Decimal
    threshold: Decimal
    score_components: Mapping[str, Decimal]
    calibrated_probability: Decimal | None
    event_ids: tuple[UUID, ...]
    evidence_window_start: datetime
    evidence_window_end: datetime
    state_revision: int
    state_hash: str
    policy_version: str = DETECTOR_POLICY_VERSION
    feature_schema_version: str = FEATURE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not re.fullmatch(GTIN_PATTERN, self.gtin):
            raise ValueError(f"invalid gtin: {self.gtin!r}")
        if not re.fullmatch(LOCATION_ID_PATTERN, self.location_key):
            raise ValueError(f"invalid location: {self.location_key!r}")
        if self.lot_id is not None and not re.fullmatch(LOT_ID_PATTERN, self.lot_id):
            raise ValueError(f"invalid lot_id: {self.lot_id!r}")
        if not self.artifact_id:
            raise ValueError("artifact_id is required")
        if len(self.feature_window_ids) != len(self.feature_versions):
            raise ValueError("feature window IDs and versions must have the same length")
        if any(version < 1 for version in self.feature_versions):
            raise ValueError("feature versions must be >= 1")
        if self.evidence_window_end < self.evidence_window_start:
            raise ValueError("evidence window is invalid")
        if self.state_revision < 0:
            raise ValueError("state_revision must be non-negative")
        _validate_hex(self.state_hash, name="state_hash")
        if not self.feature_schema_version:
            raise ValueError("feature_schema_version is required")
        if not self.policy_version:
            raise ValueError("policy_version is required")
        for name, value in self.feature_values.items():
            validate_feature_name(name)
            if isinstance(value, bool) or not isinstance(value, (int, str)):
                raise ValueError(f"feature {name} must be an integer or decimal string")
        for key, value in self.context.items():
            if not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", key):
                raise ValueError(f"invalid detector context key: {key!r}")
            if not re.fullmatch(r"[A-Za-z0-9._:+-]{1,128}", value):
                raise ValueError(f"invalid detector context value for {key!r}")
        if self.calibrated_probability is not None:
            _probability(self.calibrated_probability, name="calibrated_probability")
        _decimal(self.score, name="score")
        _decimal(self.threshold, name="threshold")
        for component_name, component_value in self.score_components.items():
            if not isinstance(component_value, Decimal):
                raise ValueError(f"score component {component_name} must be a Decimal")
            _decimal(component_value, name=component_name)
        if not self.event_ids:
            raise ValueError("event_ids must contain at least one event")
        object.__setattr__(self, "feature_values", dict(sorted(self.feature_values.items())))
        object.__setattr__(self, "context", dict(sorted(self.context.items())))
        object.__setattr__(
            self,
            "score_components",
            {key: value.quantize(SCALE) for key, value in sorted(self.score_components.items())},
        )

    @property
    def entity_key(self) -> str:
        return f"{self.gtin}|{self.location_key}"

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "record_type": "detector_result",
            "family": self.family.value,
            "archetype_family": self.archetype_family,
            "reason_code": self.reason_code.value,
            "artifact_id": self.artifact_id,
            "gtin": self.gtin,
            "location_key": self.location_key,
            "lot_id": self.lot_id,
            "zone_key": self.zone_key,
            "feature_schema_version": self.feature_schema_version,
            "feature_window_ids": [str(value) for value in self.feature_window_ids],
            "feature_versions": list(self.feature_versions),
            "feature_values": dict(self.feature_values),
            "context": dict(self.context),
            "context_level": self.context_level,
            "shrinkage": _decimal_string(self.shrinkage),
            "effective_sample": _decimal_string(self.effective_sample),
            "baseline_value": _decimal_string(self.baseline_value),
            "variance_floor": _decimal_string(self.variance_floor),
            "score": _decimal_string(self.score),
            "threshold": _decimal_string(self.threshold),
            "score_components": {
                key: _decimal_string(value) for key, value in self.score_components.items()
            },
            "calibrated_probability": (
                _decimal_string(self.calibrated_probability)
                if self.calibrated_probability is not None
                else None
            ),
            "event_ids": [str(value) for value in self.event_ids],
            "evidence_window_start": format_utc(self.evidence_window_start),
            "evidence_window_end": format_utc(self.evidence_window_end),
            "state_revision": self.state_revision,
            "state_hash": self.state_hash,
            "policy_version": self.policy_version,
        }

    def result_hash(self) -> str:
        return canonical_hash(self.canonical_dict())


@dataclass(frozen=True, slots=True)
class DetectionAlarm:
    """Immutable alarm/evidence record. ``opens_case`` is false for data-quality alarms."""

    alarm_id: UUID
    run_id: str
    result: DetectorResult
    raised_at: datetime
    provisional: bool = True
    opens_case: bool = True

    def __post_init__(self) -> None:
        validate_run_id(self.run_id)
        ensure_utc(self.raised_at)
        if self.provisional is False and self.opens_case is False:
            raise ValueError("a data-quality alarm cannot be promoted to a case")

    @property
    def family(self) -> DetectorFamily:
        return self.result.family

    @property
    def archetype_family(self) -> str:
        return self.result.archetype_family

    @property
    def reason_code(self) -> EvidenceReason:
        return self.result.reason_code

    @property
    def gtin(self) -> str:
        return self.result.gtin

    @property
    def location_key(self) -> str:
        return self.result.location_key

    def templated_reason(self) -> str:
        return templated_reason(self.result.reason_code, _reason_values(self.result))

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "record_type": "alarm",
            "alarm_id": str(self.alarm_id),
            "run_id": self.run_id,
            "family": self.result.family.value,
            "archetype_family": self.result.archetype_family,
            "result": self.result.canonical_dict(),
            "raised_at": format_utc(self.raised_at),
            "provisional": self.provisional,
            "opens_case": self.opens_case,
            "reason": self.templated_reason(),
        }

    def evidence_json(self) -> dict[str, Any]:
        """The immutable card body stored in ``triage.alarm.evidence_json``."""
        return self.canonical_dict()

    def alarm_hash(self) -> str:
        return canonical_hash(self.canonical_dict())


_REASON_TEMPLATES: Mapping[EvidenceReason, str] = {
    EvidenceReason.PHANTOM_RECEIPT: (
        "overdue putaway obligation {obligation_id} for {gtin} at {location_key}"
    ),
    EvidenceReason.NEGATIVE_AVAILABLE: ("available stock below zero for {gtin} at {location_key}"),
    EvidenceReason.DUPLICATE_SERIAL: "duplicate serial {serial} for {gtin} at {location_key}",
    EvidenceReason.SKU_SUBSTITUTION: (
        "scanned GTIN differs from the task or pick has no allocation for {gtin} at {location_key}"
    ),
    EvidenceReason.COLD_CHAIN: (
        "cold-chain temperature {temp_max_c} C above limit for {gtin} at {location_key}"
    ),
    EvidenceReason.WRONG_LOCATION: ("wrong or unknown location for {gtin} at {location_key}"),
    EvidenceReason.DATA_GAP: "source {source_id} reports a data gap",
    EvidenceReason.RECURRING_SHRINK: "recurring shrink signal for {gtin} at {location_key}",
    EvidenceReason.EXPIRY_DRIFT: "expiry drift signal for {gtin} at {location_key}",
    EvidenceReason.QUANTITY_MISMATCH: "quantity mismatch for {gtin} at {location_key}",
    EvidenceReason.MISSING_SCAN: "missing scan for {gtin} at {location_key}",
}


def _reason_values(result: DetectorResult) -> Mapping[str, str]:
    values: dict[str, str] = {
        "gtin": result.gtin,
        "location_key": result.location_key,
        "serial": str(result.context.get("serial", result.feature_values.get("serial", "unknown"))),
        "obligation_id": str(result.context.get("obligation_id", "unknown")),
        "source_id": str(result.context.get("source_id", "unknown")),
        "temp_max_c": str(result.feature_values.get("temp_max_c", "unknown")),
    }
    return values


def templated_reason(reason: EvidenceReason, values: Mapping[str, str]) -> str:
    """Render an enumerated template with bounded, structured values only."""
    template = _REASON_TEMPLATES[reason]
    safe: dict[str, str] = {}
    for key, value in values.items():
        if not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", value):
            safe[key] = "unknown"
        else:
            safe[key] = value
    try:
        return template.format(**safe)
    except KeyError:
        return template.format(**{name: "unknown" for name in re.findall(r"{([a-z_]+)}", template)})


@dataclass(frozen=True, slots=True)
class ArtifactManifest:
    """Content-addressed, immutable detector/baseline artifact metadata."""

    family: str
    version: str
    scope: str
    params: Mapping[str, Any]
    preprocessing: tuple[str, ...]
    calibration: Mapping[str, Any]
    feature_schema_version: str
    training_manifest_hash: str
    training_split: str
    code_version: str
    dependency_lock_hash: str
    created_at: datetime | None = None
    content_hash: str | None = None

    def __post_init__(self) -> None:
        for name in ("family", "version", "scope", "training_manifest_hash"):
            if not getattr(self, name):
                raise ValueError(f"{name} is required")
        _validate_hex(self.training_manifest_hash, name="training_manifest_hash")
        lock_hash = self.dependency_lock_hash
        if lock_hash.startswith("sha256:"):
            lock_hash = lock_hash[7:]
            object.__setattr__(self, "dependency_lock_hash", lock_hash)
        _validate_hex(lock_hash, name="dependency_lock_hash")
        if self.content_hash is not None:
            _validate_hex(self.content_hash, name="content_hash")
        if not self.feature_schema_version:
            raise ValueError("feature_schema_version is required")
        object.__setattr__(self, "params", _freeze_mapping(self.params))
        object.__setattr__(self, "calibration", _freeze_mapping(self.calibration))

    @property
    def artifact_id(self) -> str:
        if self.content_hash is not None:
            return self.content_hash
        return canonical_hash(self.canonical_dict(include_created_at=False))

    def canonical_dict(self, *, include_created_at: bool = False) -> dict[str, Any]:
        body: dict[str, Any] = {
            "family": self.family,
            "version": self.version,
            "scope": self.scope,
            "params": _jsonable(self.params),
            "preprocessing": list(self.preprocessing),
            "calibration": _jsonable(self.calibration),
            "feature_schema_version": self.feature_schema_version,
            "training_manifest_hash": self.training_manifest_hash,
            "training_split": self.training_split,
            "code_version": self.code_version,
            "dependency_lock_hash": self.dependency_lock_hash,
        }
        if include_created_at and self.created_at is not None:
            body["created_at"] = format_utc(self.created_at)
        return body


def _jsonable(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): _jsonable(item)
            for key, item in sorted(value.items(), key=lambda x: str(x[0]))
        }
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, Decimal):
        return _decimal_string(value)
    if isinstance(value, bool) or value is None or isinstance(value, (int, str)):
        return value
    if isinstance(value, float):
        raise ValueError("floats are not allowed in detector artifacts")
    if isinstance(value, datetime):
        return format_utc(value)
    return str(value)


def _freeze_mapping(value: Mapping[str, Any]) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError("artifact section must be a mapping")
    return dict(sorted((str(key), item) for key, item in value.items()))


@dataclass(frozen=True, slots=True)
class RegistryEntry:
    family: str
    scope: str
    artifact_id: str
    version: str
    updated_at: datetime

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "family": self.family,
            "scope": self.scope,
            "artifact_id": self.artifact_id,
            "version": self.version,
            "updated_at": format_utc(self.updated_at),
        }


@dataclass(frozen=True, slots=True)
class PromotionRecord:
    promotion_id: UUID
    family: str
    scope: str
    from_artifact_id: str | None
    to_artifact_id: str
    reason_code: str
    actor_role: str
    promoted_at: datetime

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "promotion_id": str(self.promotion_id),
            "family": self.family,
            "scope": self.scope,
            "from_artifact_id": self.from_artifact_id,
            "to_artifact_id": self.to_artifact_id,
            "reason_code": self.reason_code,
            "actor_role": self.actor_role,
            "promoted_at": format_utc(self.promoted_at),
        }


@dataclass(frozen=True, slots=True)
class PlattCalibration:
    """Per-family Platt parameters. Kept in the domain so artifacts can hash them."""

    family: DetectorFamily
    intercept: Decimal
    slope: Decimal
    positives: int
    negatives: int
    method: CalibrationMethod = CalibrationMethod.PLATT

    def probability(self, score: Decimal) -> Decimal:
        import math

        linear = float(self.intercept) + float(self.slope) * float(score)
        if linear >= 0:
            value = 1.0 / (1.0 + math.exp(-linear))
        else:
            exp_value = math.exp(linear)
            value = exp_value / (1.0 + exp_value)
        return Decimal(str(min(1.0, max(0.0, value)))).quantize(SCALE)

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "family": self.family.value,
            "method": self.method.value,
            "intercept": _decimal_string(self.intercept),
            "slope": _decimal_string(self.slope),
            "positives": self.positives,
            "negatives": self.negatives,
        }


@dataclass(frozen=True, slots=True)
class BaselineConfig:
    version: str = "baseline.v1"
    contexts: tuple[ModelContext, ...] = CONTEXT_ORDER
    count_model: str = "gamma_poisson"
    quantity_model: str = "normal_normal"
    tau_method: str = "method_of_moments"
    variance_floor_epsilon: Decimal = Decimal("0.000001")
    robust_scale_factor: Decimal = Decimal("1.4826")
    minimum_support: int = 5
    candidate_threshold: Decimal = Decimal("1.5")
    calendar_strata: tuple[str, ...] = ("shift", "day_type")
    half_life_days: Mapping[str, int] = field(default_factory=lambda: {"A": 14, "B": 30, "C": 90})
    calendar_refit: str = "daily"

    def __post_init__(self) -> None:
        if self.count_model not in {"gamma_poisson", "poisson"}:
            raise ValueError("unsupported count model")
        if self.quantity_model not in {"normal_normal", "normal"}:
            raise ValueError("unsupported quantity model")
        if self.minimum_support < 1:
            raise ValueError("minimum_support must be >= 1")
        if self.variance_floor_epsilon <= 0:
            raise ValueError("variance_floor_epsilon must be positive")
        for days in self.half_life_days.values():
            if days < 1:
                raise ValueError("calendar half-life must be >= 1 day")

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "contexts": [context.value for context in self.contexts],
            "count_model": self.count_model,
            "quantity_model": self.quantity_model,
            "tau_method": self.tau_method,
            "variance_floor_epsilon": _decimal_string(self.variance_floor_epsilon),
            "robust_scale_factor": _decimal_string(self.robust_scale_factor),
            "minimum_support": self.minimum_support,
            "candidate_threshold": _decimal_string(self.candidate_threshold),
            "calendar": {
                "strata": list(self.calendar_strata),
                "half_life_days": dict(sorted(self.half_life_days.items())),
                "refit": self.calendar_refit,
            },
        }

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> BaselineConfig:
        allowed = set(cls.__dataclass_fields__) | {"calendar"}
        unknown = set(raw) - allowed
        if unknown:
            raise ValueError(f"unknown baseline fields: {sorted(unknown)}")
        calendar_raw = raw.get("calendar", {})
        if not isinstance(calendar_raw, Mapping):
            raise ValueError("calendar must be a mapping")
        unknown_calendar = set(calendar_raw) - {"strata", "half_life_days", "refit"}
        if unknown_calendar:
            raise ValueError(f"unknown calendar fields: {sorted(unknown_calendar)}")
        half_life_raw = calendar_raw.get("half_life_days", {"A": 14, "B": 30, "C": 90})
        if not isinstance(half_life_raw, Mapping):
            raise ValueError("half_life_days must be a mapping")
        return cls(
            version=_text(raw.get("version", "baseline.v1"), name="baseline.version"),
            contexts=tuple(
                ModelContext(str(value))
                for value in raw.get("contexts", [context.value for context in CONTEXT_ORDER])
            ),
            count_model=_text(raw.get("count_model", "gamma_poisson"), name="count_model"),
            quantity_model=_text(raw.get("quantity_model", "normal_normal"), name="quantity_model"),
            tau_method=_text(raw.get("tau_method", "method_of_moments"), name="tau_method"),
            variance_floor_epsilon=_quantized(
                raw.get("variance_floor_epsilon", "0.000001"), name="variance_floor_epsilon"
            ),
            robust_scale_factor=_quantized(
                raw.get("robust_scale_factor", "1.4826"), name="robust_scale_factor"
            ),
            minimum_support=_int(raw.get("minimum_support", 5), name="minimum_support"),
            candidate_threshold=_quantized(
                raw.get("candidate_threshold", "1.5"), name="candidate_threshold"
            ),
            calendar_strata=tuple(
                _text(value, name="calendar.strata")
                for value in calendar_raw.get("strata", ["shift", "day_type"])
            ),
            half_life_days={
                _text(key, name="calendar.half_life_days"): _int(
                    value, name="calendar.half_life_days", minimum=1
                )
                for key, value in half_life_raw.items()
            },
            calendar_refit=_text(calendar_raw.get("refit", "daily"), name="calendar.refit"),
        )


@dataclass(frozen=True, slots=True)
class FamilyDefinition:
    family: DetectorFamily
    enabled: bool
    threshold: Decimal = Decimal("3.5")
    options: Mapping[str, Any] = field(default_factory=dict)

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "threshold": _decimal_string(self.threshold),
            **dict(sorted(self.options.items())),
        }


@dataclass(frozen=True, slots=True)
class CandidateRateConfig:
    per_zone_per_hour: int = 25
    per_run_per_hour: int = 250
    stage2_min_score: Decimal = Decimal("2.0")
    duplicate_window_minutes: int = 60
    per_family_per_entity: int = 1

    def __post_init__(self) -> None:
        if self.per_zone_per_hour < 1 or self.per_run_per_hour < 1:
            raise ValueError("candidate limits must be positive")
        if self.duplicate_window_minutes < 0:
            raise ValueError("duplicate window must be non-negative")

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "per_zone_per_hour": self.per_zone_per_hour,
            "per_run_per_hour": self.per_run_per_hour,
            "stage2_min_score": _decimal_string(self.stage2_min_score),
            "duplicate_window_minutes": self.duplicate_window_minutes,
            "per_family_per_entity": self.per_family_per_entity,
        }


@dataclass(frozen=True, slots=True)
class FamiliesConfig:
    version: str = "families.v1"
    feature_schema: str = FEATURE_SCHEMA_VERSION
    families: Mapping[DetectorFamily, FamilyDefinition] = field(default_factory=dict)
    candidate_rate: CandidateRateConfig = field(default_factory=CandidateRateConfig)

    def enabled(self, family: DetectorFamily) -> bool:
        definition = self.families.get(family)
        return definition is not None and definition.enabled

    def threshold(self, family: DetectorFamily, default: str = "3.5") -> Decimal:
        definition = self.families.get(family)
        return definition.threshold if definition is not None else Decimal(default)

    def options(self, family: DetectorFamily) -> Mapping[str, Any]:
        definition = self.families.get(family)
        return definition.options if definition is not None else {}

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "feature_schema": self.feature_schema,
            "families": {
                family.value: definition.canonical_dict()
                for family, definition in sorted(
                    self.families.items(), key=lambda item: item[0].value
                )
            },
            "candidate_rate": self.candidate_rate.canonical_dict(),
        }

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> FamiliesConfig:
        allowed = {"version", "feature_schema", "families", "candidate_rate", "alarm_suppression"}
        unknown = set(raw) - allowed
        if unknown:
            raise ValueError(f"unknown families fields: {sorted(unknown)}")
        families_raw = raw.get("families", {})
        if not isinstance(families_raw, Mapping):
            raise ValueError("families must be a mapping")
        families: dict[DetectorFamily, FamilyDefinition] = {}
        for name, value in families_raw.items():
            if not isinstance(value, Mapping):
                raise ValueError("each family must be a mapping")
            family = DetectorFamily(str(name))
            allowed_family = {
                "enabled",
                "threshold",
                "max_trees",
                "seed",
                "min_support",
                "repertoire_cap",
                "dimensions",
            }
            unknown_family = set(value) - allowed_family
            if unknown_family:
                raise ValueError(f"unknown family fields for {name}: {sorted(unknown_family)}")
            enabled = _bool(value.get("enabled", False), name=f"{name}.enabled")
            threshold = _quantized(value.get("threshold", "3.5"), name=f"{name}.threshold")
            options = {key: value[key] for key in value if key not in {"enabled", "threshold"}}
            families[family] = FamilyDefinition(
                family=family, enabled=enabled, threshold=threshold, options=options
            )
        rate_raw = raw.get("candidate_rate", {})
        if not isinstance(rate_raw, Mapping):
            raise ValueError("candidate_rate must be a mapping")
        allowed_rate = set(CandidateRateConfig.__dataclass_fields__)
        unknown_rate = set(rate_raw) - allowed_rate
        if unknown_rate:
            raise ValueError(f"unknown candidate_rate fields: {sorted(unknown_rate)}")
        rate = CandidateRateConfig(
            per_zone_per_hour=_int(
                rate_raw.get("per_zone_per_hour", 25), name="per_zone_per_hour", minimum=1
            ),
            per_run_per_hour=_int(
                rate_raw.get("per_run_per_hour", 250), name="per_run_per_hour", minimum=1
            ),
            stage2_min_score=_quantized(
                rate_raw.get("stage2_min_score", "2.0"), name="stage2_min_score"
            ),
            duplicate_window_minutes=_int(
                rate_raw.get("duplicate_window_minutes", 60),
                name="duplicate_window_minutes",
            ),
            per_family_per_entity=_int(
                rate_raw.get("per_family_per_entity", 1), name="per_family_per_entity"
            ),
        )
        suppression = raw.get("alarm_suppression", {})
        if isinstance(suppression, Mapping) and "duplicate_window_minutes" in suppression:
            rate = CandidateRateConfig(
                per_zone_per_hour=rate.per_zone_per_hour,
                per_run_per_hour=rate.per_run_per_hour,
                stage2_min_score=rate.stage2_min_score,
                duplicate_window_minutes=_int(
                    suppression["duplicate_window_minutes"],
                    name="alarm_suppression.duplicate_window_minutes",
                ),
                per_family_per_entity=_int(
                    suppression.get("per_family_per_entity", rate.per_family_per_entity),
                    name="alarm_suppression.per_family_per_entity",
                ),
            )
        return cls(
            version=_text(raw.get("version", "families.v1"), name="families.version"),
            feature_schema=_text(
                raw.get("feature_schema", FEATURE_SCHEMA_VERSION), name="feature_schema"
            ),
            families=families,
            candidate_rate=rate,
        )


@dataclass(frozen=True, slots=True)
class CalibrationConfig:
    version: str = "calibration.v1"
    method: str = "platt"
    isotonic_min_positives: int = 200
    case_probability: str = "max"
    meta_model: str = "ablation"
    bins: tuple[Decimal, ...] = (
        Decimal("0.0"),
        Decimal("0.1"),
        Decimal("0.2"),
        Decimal("0.3"),
        Decimal("0.4"),
        Decimal("0.5"),
        Decimal("0.6"),
        Decimal("0.7"),
        Decimal("0.8"),
        Decimal("0.9"),
        Decimal("1.0"),
    )
    min_family_positives: int = 3

    def __post_init__(self) -> None:
        if self.method not in {"platt", "isotonic", "none"}:
            raise ValueError("unsupported calibration method")
        if self.case_probability not in {"max", "logistic_meta"}:
            raise ValueError("unsupported case probability rule")
        if len(self.bins) < 2 or any(
            left >= right for left, right in zip(self.bins, self.bins[1:], strict=False)
        ):
            raise ValueError("calibration bins must be strictly increasing")

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "method": self.method,
            "isotonic_min_positives": self.isotonic_min_positives,
            "case_probability": self.case_probability,
            "meta_model": self.meta_model,
            "bins": [_decimal_string(value) for value in self.bins],
            "min_family_positives": self.min_family_positives,
        }

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> CalibrationConfig:
        allowed = set(cls.__dataclass_fields__)
        unknown = set(raw) - allowed
        if unknown:
            raise ValueError(f"unknown calibration fields: {sorted(unknown)}")
        return cls(
            version=_text(raw.get("version", "calibration.v1"), name="calibration.version"),
            method=_text(raw.get("method", "platt"), name="method"),
            isotonic_min_positives=_int(
                raw.get("isotonic_min_positives", 200), name="isotonic_min_positives"
            ),
            case_probability=_text(raw.get("case_probability", "max"), name="case_probability"),
            meta_model=_text(raw.get("meta_model", "ablation"), name="meta_model"),
            bins=tuple(
                _quantized(value, name="calibration.bins")
                for value in raw.get(
                    "bins",
                    ["0.0", "0.1", "0.2", "0.3", "0.4", "0.5", "0.6", "0.7", "0.8", "0.9", "1.0"],
                )
            ),
            min_family_positives=_int(
                raw.get("min_family_positives", 3), name="min_family_positives"
            ),
        )


@dataclass(frozen=True, slots=True)
class TournamentConfig:
    version: str = "tournament.v1"
    preregistration: str = "phase4.v1"
    primary_metric: str = "case_precision_injection_only"
    secondary_metrics: tuple[str, ...] = ()
    selection_rule: str = ""
    minimum_positives: int = 3
    multiplicity: Mapping[str, str] = field(
        default_factory=lambda: {"method": "holm_bonferroni", "alpha": "0.05"}
    )
    arms: tuple[Mapping[str, Any], ...] = ()
    seeds: tuple[int, ...] = (17,)
    resamples: int = 500
    negative_controls: tuple[str, ...] = ()

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "preregistration": self.preregistration,
            "primary_metric": self.primary_metric,
            "secondary_metrics": list(self.secondary_metrics),
            "selection_rule": self.selection_rule.strip(),
            "minimum_positives": self.minimum_positives,
            "multiplicity": dict(sorted(self.multiplicity.items())),
            "arms": [_jsonable(dict(row)) for row in self.arms],
            "seeds": list(self.seeds),
            "resamples": self.resamples,
            "negative_controls": list(self.negative_controls),
        }

    def registration_hash(self) -> str:
        return canonical_hash(self.canonical_dict())

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> TournamentConfig:
        allowed = set(cls.__dataclass_fields__)
        unknown = set(raw) - allowed
        if unknown:
            raise ValueError(f"unknown tournament fields: {sorted(unknown)}")
        arms_raw = raw.get("arms", [])
        if not isinstance(arms_raw, Sequence) or isinstance(arms_raw, (str, bytes)):
            raise ValueError("arms must be a list")
        seeds_raw = raw.get("seeds", [17])
        if not isinstance(seeds_raw, Sequence) or isinstance(seeds_raw, (str, bytes)):
            raise ValueError("seeds must be a list")
        negative_raw = raw.get("negative_controls", [])
        if not isinstance(negative_raw, Sequence) or isinstance(negative_raw, (str, bytes)):
            raise ValueError("negative_controls must be a list")
        return cls(
            version=_text(raw.get("version", "tournament.v1"), name="tournament.version"),
            preregistration=_text(raw.get("preregistration", "phase4.v1"), name="preregistration"),
            primary_metric=_text(
                raw.get("primary_metric", "case_precision_injection_only"),
                name="primary_metric",
            ),
            secondary_metrics=tuple(
                _text(value, name="secondary_metrics") for value in raw.get("secondary_metrics", [])
            ),
            selection_rule=_text(
                raw.get("selection_rule", "pre-registered"), name="selection_rule"
            ),
            minimum_positives=_int(raw.get("minimum_positives", 3), name="minimum_positives"),
            multiplicity=_string_mapping(
                raw.get("multiplicity", {"method": "holm_bonferroni", "alpha": "0.05"}),
                name="multiplicity",
            ),
            arms=tuple(dict(row) for row in arms_raw if isinstance(row, Mapping)),
            seeds=tuple(_int(value, name="seed") for value in seeds_raw),
            resamples=_int(raw.get("resamples", 500), name="resamples", minimum=1),
            negative_controls=tuple(
                _text(value, name="negative_controls") for value in negative_raw
            ),
        )


__all__ = [
    "CONTEXT_ORDER",
    "DETECTION_ALARM_NAMESPACE",
    "DETECTOR_POLICY_VERSION",
    "FEATURES_V2",
    "FEATURE_KINDS",
    "FEATURE_SCHEMA_VERSION",
    "CalibrationConfig",
    "CalibrationMethod",
    "CandidateRateConfig",
    "DetectionAlarm",
    "DetectorFamily",
    "DetectorResult",
    "FamiliesConfig",
    "FamilyDefinition",
    "FeatureKind",
    "FeatureSpec",
    "FeatureVector",
    "ModelContext",
    "PlattCalibration",
    "PromotionRecord",
    "RegistryEntry",
    "TournamentConfig",
    "canonical_hash",
    "detection_alarm_id_for",
    "feature_schema_hash",
    "templated_reason",
    "validate_feature_name",
]
