"""Phase 3 evaluation value objects (architecture §9).

These types are the shared vocabulary of the simulator, the sealed truth store, the
case-to-episode matcher and the reports. They are pure domain values: no YAML, no database,
no adapters. ``canonical_dict`` is the hash scope; ``to_row`` is the Parquet/JSON scope.

Safety rules that the types enforce:

* no free text, operator/employee/user/device identifiers or notes;
* quantities are ``Decimal(18,3)``; value at risk is integer cents;
* injection parameters use a strict key/value pattern so an unchecked payload cannot
  smuggle prose into the sealed truth store;
* a truth episode is immutable and carries its tolerance version.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid5

from immune.domain.ids import (
    GTIN_PATTERN,
    LOCATION_ID_PATTERN,
    LOT_ID_PATTERN,
    SERIAL_PATTERN,
    validate_run_id,
)
from immune.domain.quantity import QUANTITY_PLACES
from immune.domain.time import ensure_utc, format_utc

ZERO = Decimal("0.000")
_PARAMETER_KEY = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_PARAMETER_VALUE = re.compile(r"^[A-Za-z0-9._:+-]{1,64}$")
_SPLIT_NAME = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")

INJECTION_NAMESPACE = uuid5(UUID("6f9619ff-8b86-d011-b42d-00c04fc964ff"), "injection")
EPISODE_NAMESPACE = uuid5(UUID("6f9619ff-8b86-d011-b42d-00c04fc964ff"), "episode")
MUTATION_NAMESPACE = uuid5(UUID("6f9619ff-8b86-d011-b42d-00c04fc964ff"), "physical_mutation")
DATASET_NAMESPACE = uuid5(UUID("6f9619ff-8b86-d011-b42d-00c04fc964ff"), "dataset")


def _q(value: Decimal) -> Decimal:
    return value.quantize(QUANTITY_PLACES)


def _decimal(raw: object, *, name: str) -> Decimal:
    try:
        value = Decimal(str(raw))
    except ArithmeticError as exc:  # pragma: no cover - Decimal raises InvalidOperation
        raise ValueError(f"{name} must be a decimal string") from exc
    if not value.is_finite():
        raise ValueError(f"{name} must be finite")
    return _q(value)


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


def _text(raw: object, *, name: str) -> str:
    if not isinstance(raw, str) or not raw:
        raise ValueError(f"{name} must be a non-empty string")
    return raw


def _datetime(raw: object, *, name: str) -> datetime:
    if not isinstance(raw, str):
        raise ValueError(f"{name} must be an ISO-8601 string")
    try:
        value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{name} must be an ISO-8601 timestamp") from exc
    return ensure_utc(value)


class FailureArchetype(StrEnum):
    """The eight injectable failure archetypes from architecture §9.2."""

    PHANTOM_RECEIPT = "phantom_receipt"
    WRONG_LOCATION_PUTAWAY = "wrong_location_putaway"
    SKU_SUBSTITUTION = "sku_substitution"
    NEGATIVE_AVAILABLE = "negative_available"
    DUPLICATE_SERIAL = "duplicate_serial"
    COLD_CHAIN = "cold_chain"
    EXPIRY_DRIFT = "expiry_drift"
    RECURRING_SHRINK = "recurring_shrink"


class EpisodeArchetype(StrEnum):
    """Episode labels: the eight archetypes plus honest divergence labels.

    ``quantity_mismatch`` and ``missing_scan`` are not injections. They label natural
    physical/record divergence found by the all-truth sweep, so the all-truth report does
    not pretend every divergence was injected.
    """

    PHANTOM_RECEIPT = "phantom_receipt"
    WRONG_LOCATION_PUTAWAY = "wrong_location_putaway"
    SKU_SUBSTITUTION = "sku_substitution"
    NEGATIVE_AVAILABLE = "negative_available"
    DUPLICATE_SERIAL = "duplicate_serial"
    COLD_CHAIN = "cold_chain"
    EXPIRY_DRIFT = "expiry_drift"
    RECURRING_SHRINK = "recurring_shrink"
    QUANTITY_MISMATCH = "quantity_mismatch"
    MISSING_SCAN = "missing_scan"


class EpisodeSource(StrEnum):
    INJECTION = "injection"
    DIVERGENCE = "divergence"


class Severity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class MutationSource(StrEnum):
    PHYSICAL = "physical"
    OBSERVED = "observed"


class BalanceField(StrEnum):
    ON_HAND = "on_hand"
    ALLOCATED = "allocated"


class MutationReason(StrEnum):
    RECEIPT = "receipt"
    PUTAWAY = "putaway"
    MOVE = "move"
    PICK = "pick"
    RETURN = "return"
    COUNT_CORRECTION = "count_correction"
    ALLOCATE = "allocate"
    DEALLOCATE = "deallocate"
    TEMPERATURE = "temperature"
    EXPIRY = "expiry"
    SHRINK = "shrink"
    PHANTOM = "phantom"
    OPENING = "opening"


class LegitimatePattern(StrEnum):
    SLOW_PUTAWAY = "slow_putaway"
    BULK_MOVE = "bulk_move"
    PLANNED_QUARANTINE = "planned_quarantine"
    MAINTENANCE_FREEZE = "maintenance_freeze"
    QUIET_NIGHT = "quiet_night"


def _validate_key(value: str, pattern: str, *, name: str) -> str:
    if not re.fullmatch(pattern, value):
        raise ValueError(f"invalid {name}: {value!r}")
    return value


def _validate_parameters(parameters: Mapping[str, str]) -> dict[str, str]:
    cleaned: dict[str, str] = {}
    for key, value in parameters.items():
        if not _PARAMETER_KEY.fullmatch(str(key)):
            raise ValueError(f"invalid injection parameter key: {key!r}")
        if not _PARAMETER_VALUE.fullmatch(str(value)):
            raise ValueError(f"invalid injection parameter value for {key!r}")
        cleaned[str(key)] = str(value)
    return cleaned


def injection_id_for(run_id: str, archetype: FailureArchetype, ordinal: int) -> UUID:
    validate_run_id(run_id)
    return uuid5(INJECTION_NAMESPACE, f"{run_id}:{archetype.value}:{ordinal}")


def episode_id_for(
    run_id: str,
    archetype: EpisodeArchetype,
    started_at: datetime,
    key: str,
) -> UUID:
    validate_run_id(run_id)
    return uuid5(
        EPISODE_NAMESPACE,
        f"{run_id}:{archetype.value}:{format_utc(ensure_utc(started_at))}:{key}",
    )


def mutation_id_for(
    run_id: str, source: MutationSource, occurred_at: datetime, key: str, ordinal: int
) -> UUID:
    validate_run_id(run_id)
    return uuid5(
        MUTATION_NAMESPACE,
        f"{run_id}:{source.value}:{format_utc(ensure_utc(occurred_at))}:{key}:{ordinal}",
    )


def dataset_id_for(
    *, scenario_hash: str, seed: int, noise_profile_hash: str, split: str, code_version: str
) -> str:
    """Deterministic dataset identifier from the plan's tuple (no wall clock)."""
    identity = "|".join((scenario_hash, str(seed), noise_profile_hash, split, code_version))
    return "ds-" + uuid5(DATASET_NAMESPACE, identity).hex[:20]


@dataclass(frozen=True, slots=True)
class DemandProfile:
    mode: str = "synthetic"
    sku_count: int = 24
    receipts_per_day: int = 6
    orders_per_day: int = 8
    moves_per_day: int = 4
    temperature_readings_per_day: int = 6
    unit_value_cents: int = 500

    def __post_init__(self) -> None:
        if self.mode != "synthetic":
            raise ValueError("Phase 3 supports synthetic demand only; M5 is optional future work")
        for name in (
            "sku_count",
            "receipts_per_day",
            "orders_per_day",
            "moves_per_day",
            "temperature_readings_per_day",
            "unit_value_cents",
        ):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} must be non-negative")
        if self.sku_count < 1:
            raise ValueError("sku_count must be >= 1")

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "sku_count": self.sku_count,
            "receipts_per_day": self.receipts_per_day,
            "orders_per_day": self.orders_per_day,
            "moves_per_day": self.moves_per_day,
            "temperature_readings_per_day": self.temperature_readings_per_day,
            "unit_value_cents": self.unit_value_cents,
        }

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> DemandProfile:
        allowed = {
            "mode",
            "sku_count",
            "receipts_per_day",
            "orders_per_day",
            "moves_per_day",
            "temperature_readings_per_day",
            "unit_value_cents",
        }
        unknown = set(raw) - allowed
        if unknown:
            raise ValueError(f"unknown demand fields: {sorted(unknown)}")
        return cls(
            mode=_text(raw.get("mode", "synthetic"), name="demand.mode"),
            sku_count=_int(raw.get("sku_count", 24), name="demand.sku_count", minimum=1),
            receipts_per_day=_int(raw.get("receipts_per_day", 6), name="demand.receipts_per_day"),
            orders_per_day=_int(raw.get("orders_per_day", 8), name="demand.orders_per_day"),
            moves_per_day=_int(raw.get("moves_per_day", 4), name="demand.moves_per_day"),
            temperature_readings_per_day=_int(
                raw.get("temperature_readings_per_day", 6),
                name="demand.temperature_readings_per_day",
            ),
            unit_value_cents=_int(
                raw.get("unit_value_cents", 500),
                name="demand.unit_value_cents",
                minimum=1,
            ),
        )


@dataclass(frozen=True, slots=True)
class EvaluationScenario:
    name: str
    version: int
    run_id: str
    seed: int
    start: datetime
    days: int
    tick_minutes: int
    split: str
    noise_profile: str
    demand: DemandProfile = field(default_factory=DemandProfile)
    archetypes: tuple[FailureArchetype, ...] = ()
    injections_per_archetype: int = 1
    legitimate_patterns: tuple[LegitimatePattern, ...] = ()

    def __post_init__(self) -> None:
        validate_run_id(self.run_id)
        ensure_utc(self.start)
        if self.version < 1:
            raise ValueError("scenario version must be >= 1")
        if self.days < 1:
            raise ValueError("days must be >= 1")
        if self.tick_minutes < 1:
            raise ValueError("tick_minutes must be >= 1")
        if self.injections_per_archetype < 0:
            raise ValueError("injections_per_archetype must be non-negative")
        if not _SPLIT_NAME.fullmatch(self.split):
            raise ValueError(f"invalid split: {self.split!r}")
        if not _SPLIT_NAME.fullmatch(self.noise_profile):
            raise ValueError(f"invalid noise profile: {self.noise_profile!r}")

    @property
    def horizon_hours(self) -> int:
        return self.days * 24

    @property
    def run_end(self) -> datetime:
        return self.start + timedelta(days=self.days)

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "run_id": self.run_id,
            "seed": self.seed,
            "start": format_utc(self.start),
            "days": self.days,
            "tick_minutes": self.tick_minutes,
            "split": self.split,
            "noise_profile": self.noise_profile,
            "demand": self.demand.canonical_dict(),
            "archetypes": [archetype.value for archetype in self.archetypes],
            "injections_per_archetype": self.injections_per_archetype,
            "legitimate_patterns": [pattern.value for pattern in self.legitimate_patterns],
        }

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> EvaluationScenario:
        allowed = {
            "name",
            "version",
            "run_id",
            "seed",
            "start",
            "days",
            "tick_minutes",
            "split",
            "noise_profile",
            "demand",
            "archetypes",
            "injections_per_archetype",
            "legitimate_patterns",
        }
        unknown = set(raw) - allowed
        if unknown:
            raise ValueError(f"unknown scenario fields: {sorted(unknown)}")
        demand_raw = raw.get("demand", {})
        if not isinstance(demand_raw, Mapping):
            raise ValueError("demand must be a mapping")
        archetypes_raw = raw.get("archetypes", [])
        if not isinstance(archetypes_raw, list):
            raise ValueError("archetypes must be a list")
        patterns_raw = raw.get("legitimate_patterns", [])
        if not isinstance(patterns_raw, list):
            raise ValueError("legitimate_patterns must be a list")
        return cls(
            name=_text(raw["name"], name="name"),
            version=_int(raw["version"], name="version", minimum=1),
            run_id=_text(raw["run_id"], name="run_id"),
            seed=_int(raw["seed"], name="seed"),
            start=_datetime(raw["start"], name="start"),
            days=_int(raw["days"], name="days", minimum=1),
            tick_minutes=_int(raw["tick_minutes"], name="tick_minutes", minimum=1),
            split=_text(raw["split"], name="split"),
            noise_profile=_text(raw["noise_profile"], name="noise_profile"),
            demand=DemandProfile.from_mapping(demand_raw),
            archetypes=tuple(FailureArchetype(str(value)) for value in archetypes_raw),
            injections_per_archetype=_int(
                raw.get("injections_per_archetype", 1),
                name="injections_per_archetype",
            ),
            legitimate_patterns=tuple(LegitimatePattern(str(value)) for value in patterns_raw),
        )


@dataclass(frozen=True, slots=True)
class NoiseProfile:
    version: str
    scan_miss_rate: Decimal
    scan_delay_minutes: int
    duplicate_rate: Decimal
    sensor_latency_minutes: int
    wrong_scan_rate: Decimal
    outage_rate: Decimal
    outage_duration_minutes: int
    correction_rate: Decimal
    calibration_source: str
    calibration_version: str

    def __post_init__(self) -> None:
        if not self.version:
            raise ValueError("noise profile version is required")
        for name in (
            "scan_miss_rate",
            "duplicate_rate",
            "wrong_scan_rate",
            "outage_rate",
            "correction_rate",
        ):
            value = getattr(self, name)
            if value < 0 or value > 1:
                raise ValueError(f"{name} must be in [0,1]")
        for name in (
            "scan_delay_minutes",
            "sensor_latency_minutes",
            "outage_duration_minutes",
        ):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} must be non-negative")

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "scan_miss_rate": self.scan_miss_rate,
            "scan_delay_minutes": self.scan_delay_minutes,
            "duplicate_rate": self.duplicate_rate,
            "sensor_latency_minutes": self.sensor_latency_minutes,
            "wrong_scan_rate": self.wrong_scan_rate,
            "outage_rate": self.outage_rate,
            "outage_duration_minutes": self.outage_duration_minutes,
            "correction_rate": self.correction_rate,
            "calibration_source": self.calibration_source,
            "calibration_version": self.calibration_version,
        }

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> NoiseProfile:
        allowed = set(cls.__dataclass_fields__)
        unknown = set(raw) - allowed
        if unknown:
            raise ValueError(f"unknown noise profile fields: {sorted(unknown)}")
        return cls(
            version=_text(raw["version"], name="noise.version"),
            scan_miss_rate=_decimal(raw["scan_miss_rate"], name="scan_miss_rate"),
            scan_delay_minutes=_int(raw["scan_delay_minutes"], name="scan_delay_minutes"),
            duplicate_rate=_decimal(raw["duplicate_rate"], name="duplicate_rate"),
            sensor_latency_minutes=_int(
                raw["sensor_latency_minutes"], name="sensor_latency_minutes"
            ),
            wrong_scan_rate=_decimal(raw["wrong_scan_rate"], name="wrong_scan_rate"),
            outage_rate=_decimal(raw["outage_rate"], name="outage_rate"),
            outage_duration_minutes=_int(
                raw["outage_duration_minutes"], name="outage_duration_minutes"
            ),
            correction_rate=_decimal(raw["correction_rate"], name="correction_rate"),
            calibration_source=_text(raw["calibration_source"], name="calibration_source"),
            calibration_version=_text(raw["calibration_version"], name="calibration_version"),
        )


@dataclass(frozen=True, slots=True)
class TolerancePolicy:
    version: str
    quantity_ratio: Decimal = Decimal("0.02")
    quantity_units: Decimal = Decimal("1.000")
    cold_chain_minutes: int = 15
    location_mode: str = "exact_or_zone"
    pre_grace_hours: int = 2
    post_grace_hours: int = 24
    expiry_fefo_days: int = 7
    unit_value_cents: int = 500

    def __post_init__(self) -> None:
        if not self.version:
            raise ValueError("tolerance version is required")
        if self.quantity_ratio < 0 or self.quantity_units < 0:
            raise ValueError("quantity tolerances must be non-negative")
        if self.location_mode not in {"exact", "exact_or_zone", "zone"}:
            raise ValueError(f"unsupported location mode: {self.location_mode!r}")
        if self.pre_grace_hours < 0 or self.post_grace_hours < 0:
            raise ValueError("grace windows must be non-negative")

    def quantity_bound(self, expected: Decimal) -> Decimal:
        return max(self.quantity_units, _q(abs(expected) * self.quantity_ratio))

    def quantities_diverge(self, expected: Decimal, observed: Decimal) -> bool:
        return abs(_q(expected) - _q(observed)) > self.quantity_bound(expected)

    @property
    def pre_grace(self) -> timedelta:
        return timedelta(hours=self.pre_grace_hours)

    @property
    def post_grace(self) -> timedelta:
        return timedelta(hours=self.post_grace_hours)

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "quantity_ratio": self.quantity_ratio,
            "quantity_units": self.quantity_units,
            "cold_chain_minutes": self.cold_chain_minutes,
            "location_mode": self.location_mode,
            "pre_grace_hours": self.pre_grace_hours,
            "post_grace_hours": self.post_grace_hours,
            "expiry_fefo_days": self.expiry_fefo_days,
            "unit_value_cents": self.unit_value_cents,
        }

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> TolerancePolicy:
        allowed = set(cls.__dataclass_fields__)
        unknown = set(raw) - allowed
        if unknown:
            raise ValueError(f"unknown tolerance fields: {sorted(unknown)}")
        return cls(
            version=_text(raw["version"], name="tolerances.version"),
            quantity_ratio=_decimal(raw.get("quantity_ratio", "0.02"), name="quantity_ratio"),
            quantity_units=_decimal(raw.get("quantity_units", "1.000"), name="quantity_units"),
            cold_chain_minutes=_int(raw.get("cold_chain_minutes", 15), name="cold_chain_minutes"),
            location_mode=_text(raw.get("location_mode", "exact_or_zone"), name="location_mode"),
            pre_grace_hours=_int(raw.get("pre_grace_hours", 2), name="pre_grace_hours"),
            post_grace_hours=_int(raw.get("post_grace_hours", 24), name="post_grace_hours"),
            expiry_fefo_days=_int(raw.get("expiry_fefo_days", 7), name="expiry_fefo_days"),
            unit_value_cents=_int(
                raw.get("unit_value_cents", 500), name="unit_value_cents", minimum=1
            ),
        )


@dataclass(frozen=True, slots=True)
class BudgetPolicy:
    version: str
    count_minutes: int = 5
    labour_cost_cents_per_minute: int = 40
    blind_count_error_units: int = 2
    a_period_days: int = 30
    b_period_days: int = 90
    c_period_days: int = 365
    random_audit_minutes: int = 5

    def __post_init__(self) -> None:
        if not self.version:
            raise ValueError("budget version is required")
        for name in (
            "count_minutes",
            "labour_cost_cents_per_minute",
            "blind_count_error_units",
            "a_period_days",
            "b_period_days",
            "c_period_days",
            "random_audit_minutes",
        ):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} must be non-negative")
        if self.count_minutes < 1:
            raise ValueError("count_minutes must be >= 1")

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "count_minutes": self.count_minutes,
            "labour_cost_cents_per_minute": self.labour_cost_cents_per_minute,
            "blind_count_error_units": self.blind_count_error_units,
            "a_period_days": self.a_period_days,
            "b_period_days": self.b_period_days,
            "c_period_days": self.c_period_days,
            "random_audit_minutes": self.random_audit_minutes,
        }

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> BudgetPolicy:
        allowed = set(cls.__dataclass_fields__)
        unknown = set(raw) - allowed
        if unknown:
            raise ValueError(f"unknown budget fields: {sorted(unknown)}")
        return cls(
            version=_text(raw["version"], name="budget.version"),
            count_minutes=_int(raw.get("count_minutes", 5), name="count_minutes"),
            labour_cost_cents_per_minute=_int(
                raw.get("labour_cost_cents_per_minute", 40),
                name="labour_cost_cents_per_minute",
            ),
            blind_count_error_units=_int(
                raw.get("blind_count_error_units", 2), name="blind_count_error_units"
            ),
            a_period_days=_int(raw.get("a_period_days", 30), name="a_period_days"),
            b_period_days=_int(raw.get("b_period_days", 90), name="b_period_days"),
            c_period_days=_int(raw.get("c_period_days", 365), name="c_period_days"),
            random_audit_minutes=_int(
                raw.get("random_audit_minutes", 5), name="random_audit_minutes"
            ),
        )


@dataclass(frozen=True, slots=True)
class SplitDefinition:
    name: str
    day_start: int
    day_end: int
    purpose: str
    sealed: bool = False
    seeds: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if not _SPLIT_NAME.fullmatch(self.name):
            raise ValueError(f"invalid split name: {self.name!r}")
        if self.day_start < 1 or self.day_end < self.day_start:
            raise ValueError("split day range is invalid")
        if self.purpose not in {
            "baseline_fitting",
            "calibration",
            "detection_holdout",
            "learning_holdout",
        }:
            raise ValueError(f"unknown split purpose: {self.purpose!r}")

    def covers(self, day: int) -> bool:
        return self.day_start <= day <= self.day_end

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "day_start": self.day_start,
            "day_end": self.day_end,
            "purpose": self.purpose,
            "sealed": self.sealed,
            "seeds": list(self.seeds),
        }


@dataclass(frozen=True, slots=True)
class SplitPolicy:
    version: str
    splits: tuple[SplitDefinition, ...]

    def __post_init__(self) -> None:
        names = [split.name for split in self.splits]
        if len(names) != len(set(names)):
            raise ValueError("split names must be unique")

    def get(self, name: str) -> SplitDefinition:
        for split in self.splits:
            if split.name == name:
                return split
        raise KeyError(f"unknown split: {name}")

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "splits": [split.canonical_dict() for split in self.splits],
        }

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> SplitPolicy:
        allowed = {"version", "splits"}
        unknown = set(raw) - allowed
        if unknown:
            raise ValueError(f"unknown split policy fields: {sorted(unknown)}")
        definitions_raw = raw["splits"]
        if not isinstance(definitions_raw, list):
            raise ValueError("splits must be a list")
        definitions: list[SplitDefinition] = []
        for item in definitions_raw:
            if not isinstance(item, Mapping):
                raise ValueError("each split must be a mapping")
            allowed_item = set(SplitDefinition.__dataclass_fields__)
            unknown_item = set(item) - allowed_item
            if unknown_item:
                raise ValueError(f"unknown split fields: {sorted(unknown_item)}")
            seeds_raw = item.get("seeds", [])
            if not isinstance(seeds_raw, list):
                raise ValueError("split seeds must be a list")
            definitions.append(
                SplitDefinition(
                    name=_text(item["name"], name="split.name"),
                    day_start=_int(item["day_start"], name="split.day_start", minimum=1),
                    day_end=_int(item["day_end"], name="split.day_end", minimum=1),
                    purpose=_text(item["purpose"], name="split.purpose"),
                    sealed=_bool(item.get("sealed", False), name="split.sealed"),
                    seeds=tuple(_int(value, name="split.seed") for value in seeds_raw),
                )
            )
        return cls(
            version=_text(raw["version"], name="splits.version"),
            splits=tuple(definitions),
        )


@dataclass(frozen=True, slots=True)
class Injection:
    injection_id: UUID
    run_id: str
    archetype: FailureArchetype
    gtin: str
    location_key: str
    started_at: datetime
    ended_at: datetime | None
    severity: Severity
    value_at_risk_cents: int
    parameters: Mapping[str, str] = field(default_factory=dict)
    lot_id: str | None = None
    serial: str | None = None
    tolerance_version: str = "tolerances.v1"

    def __post_init__(self) -> None:
        validate_run_id(self.run_id)
        _validate_key(self.gtin, GTIN_PATTERN, name="gtin")
        _validate_key(self.location_key, LOCATION_ID_PATTERN, name="location_key")
        if self.lot_id is not None:
            _validate_key(self.lot_id, LOT_ID_PATTERN, name="lot_id")
        if self.serial is not None:
            _validate_key(self.serial, SERIAL_PATTERN, name="serial")
        if self.value_at_risk_cents < 0:
            raise ValueError("value_at_risk_cents must be non-negative")
        if self.ended_at is not None and ensure_utc(self.ended_at) < ensure_utc(self.started_at):
            raise ValueError("injection end must not precede start")
        object.__setattr__(self, "parameters", _validate_parameters(self.parameters))

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "injection_id": str(self.injection_id),
            "run_id": self.run_id,
            "archetype": self.archetype.value,
            "gtin": self.gtin,
            "location_key": self.location_key,
            "lot_id": self.lot_id,
            "serial": self.serial,
            "started_at": format_utc(ensure_utc(self.started_at)),
            "ended_at": format_utc(ensure_utc(self.ended_at)) if self.ended_at else None,
            "severity": self.severity.value,
            "value_at_risk_cents": self.value_at_risk_cents,
            "parameters": dict(sorted(self.parameters.items())),
            "tolerance_version": self.tolerance_version,
        }


@dataclass(frozen=True, slots=True)
class Episode:
    episode_id: UUID
    run_id: str
    archetype: EpisodeArchetype
    source: EpisodeSource
    gtin: str
    location_key: str
    started_at: datetime
    ended_at: datetime
    severity: Severity
    value_at_risk_cents: int
    tolerance_version: str
    injection_id: UUID | None = None
    lot_id: str | None = None
    serial: str | None = None

    def __post_init__(self) -> None:
        validate_run_id(self.run_id)
        _validate_key(self.gtin, GTIN_PATTERN, name="gtin")
        _validate_key(self.location_key, LOCATION_ID_PATTERN, name="location_key")
        if self.lot_id is not None:
            _validate_key(self.lot_id, LOT_ID_PATTERN, name="lot_id")
        if self.serial is not None:
            _validate_key(self.serial, SERIAL_PATTERN, name="serial")
        if ensure_utc(self.ended_at) < ensure_utc(self.started_at):
            raise ValueError("episode end must not precede start")
        if self.value_at_risk_cents < 0:
            raise ValueError("value_at_risk_cents must be non-negative")
        if self.source is EpisodeSource.INJECTION and self.injection_id is None:
            raise ValueError("an injection episode requires an injection_id")

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "episode_id": str(self.episode_id),
            "run_id": self.run_id,
            "archetype": self.archetype.value,
            "source": self.source.value,
            "gtin": self.gtin,
            "location_key": self.location_key,
            "lot_id": self.lot_id,
            "serial": self.serial,
            "started_at": format_utc(ensure_utc(self.started_at)),
            "ended_at": format_utc(ensure_utc(self.ended_at)),
            "severity": self.severity.value,
            "value_at_risk_cents": self.value_at_risk_cents,
            "injection_id": str(self.injection_id) if self.injection_id else None,
            "tolerance_version": self.tolerance_version,
        }

    @property
    def duration_minutes(self) -> int:
        return int((ensure_utc(self.ended_at) - ensure_utc(self.started_at)).total_seconds() // 60)


def episodes_from_injections(
    injections: tuple[Injection, ...],
    tolerances: TolerancePolicy,
    *,
    run_end: datetime,
) -> tuple[Episode, ...]:
    """The guaranteed episode for every injection (the injection-only scope)."""
    episodes: list[Episode] = []
    for injection in injections:
        archetype = EpisodeArchetype(injection.archetype.value)
        ended_at = injection.ended_at or run_end
        started_at = injection.started_at
        if archetype is EpisodeArchetype.COLD_CHAIN:
            started_at = injection.started_at + timedelta(minutes=tolerances.cold_chain_minutes)
            if started_at >= ended_at:
                continue
        episodes.append(
            Episode(
                episode_id=episode_id_for(
                    injection.run_id,
                    archetype,
                    injection.started_at,
                    str(injection.injection_id),
                ),
                run_id=injection.run_id,
                archetype=archetype,
                source=EpisodeSource.INJECTION,
                gtin=injection.gtin,
                location_key=injection.location_key,
                lot_id=injection.lot_id,
                serial=injection.serial,
                started_at=started_at,
                ended_at=ended_at,
                severity=injection.severity,
                value_at_risk_cents=injection.value_at_risk_cents,
                injection_id=injection.injection_id,
                tolerance_version=tolerances.version,
            )
        )
    return tuple(sorted(episodes, key=lambda row: (row.started_at, str(row.episode_id))))


@dataclass(frozen=True, slots=True)
class BalanceMutation:
    """One append-only physical or observed balance change, at a tick.

    ``source`` separates what happened on the shelf from what the WMS recorded. The
    all-truth sweep compares the two; the simulator never writes observed events into the
    physical ledger.
    """

    mutation_id: UUID
    run_id: str
    source: MutationSource
    occurred_at: datetime
    gtin: str
    location_id: str
    lot_id: str
    field: BalanceField
    delta: Decimal
    reason: MutationReason
    injection_id: UUID | None = None
    serial: str | None = None

    def __post_init__(self) -> None:
        validate_run_id(self.run_id)
        _validate_key(self.gtin, GTIN_PATTERN, name="gtin")
        _validate_key(self.location_id, LOCATION_ID_PATTERN, name="location_id")
        _validate_key(self.lot_id, LOT_ID_PATTERN, name="lot_id")
        if not self.delta.is_finite():
            raise ValueError("mutation delta must be finite")
        if self.serial is not None:
            _validate_key(self.serial, SERIAL_PATTERN, name="serial")

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.gtin, self.location_id, self.lot_id)

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "mutation_id": str(self.mutation_id),
            "run_id": self.run_id,
            "source": self.source.value,
            "occurred_at": format_utc(ensure_utc(self.occurred_at)),
            "gtin": self.gtin,
            "location_id": self.location_id,
            "lot_id": self.lot_id,
            "field": self.field.value,
            "delta": f"{_q(self.delta):.3f}",
            "reason": self.reason.value,
            "injection_id": str(self.injection_id) if self.injection_id else None,
            "serial": self.serial,
        }


@dataclass(frozen=True, slots=True)
class PhysicalBalanceRow:
    run_id: str
    gtin: str
    location_id: str
    lot_id: str
    qty: Decimal
    allocated: Decimal = ZERO

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "gtin": self.gtin,
            "location_id": self.location_id,
            "lot_id": self.lot_id,
            "qty": f"{_q(self.qty):.3f}",
            "allocated": f"{_q(self.allocated):.3f}",
        }


@dataclass(frozen=True, slots=True)
class EvaluationCase:
    """A case as the matcher sees it, without importing the live API."""

    case_id: UUID
    run_id: str
    gtin: str
    location_key: str
    zone_key: str
    archetype_family: str
    status: str
    provisional: bool
    detection_at: datetime
    first_seen: datetime | None
    finalized_at: datetime | None
    lot_id: str | None = None
    close_reason: str | None = None
    qty: Decimal | None = None
    calibrated_probability: Decimal | None = None
    action_minutes: int | None = None
    value_at_risk_cents: int | None = None

    @property
    def unresolved(self) -> bool:
        return self.status in {
            "OPEN",
            "TRIAGED",
            "AWAITING_APPROVAL",
            "ACTIONED",
        }

    @property
    def superseded(self) -> bool:
        return self.status == "SUPERSEDED"


__all__ = [
    "BalanceField",
    "BalanceMutation",
    "BudgetPolicy",
    "DemandProfile",
    "Episode",
    "EpisodeArchetype",
    "EpisodeSource",
    "EvaluationCase",
    "EvaluationScenario",
    "FailureArchetype",
    "Injection",
    "LegitimatePattern",
    "MutationReason",
    "MutationSource",
    "NoiseProfile",
    "PhysicalBalanceRow",
    "Severity",
    "SplitDefinition",
    "SplitPolicy",
    "TolerancePolicy",
    "dataset_id_for",
    "episode_id_for",
    "episodes_from_injections",
    "injection_id_for",
    "mutation_id_for",
]
