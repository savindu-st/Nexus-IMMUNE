"""Phase 6 learning value objects and policy (architecture §5.5, §8, §9.5).

Pure types only: no YAML, database, environment, wall clock or simulation truth. Every
canonical record uses integer cents, decimal strings and UTC timestamps. Floating point is
rejected by the canonical JSON helper so hashed learning records stay reproducible.

Label rules enforced here:

* only case outcomes recorded by ``human`` or ``sim_operator`` become labels;
* ``sim_truth_eval`` is never a label source;
* ``inconclusive``, ``duplicate`` and ``superseded`` are excluded from TP/FP;
* audit labels are separate records and can never be counted as case precision.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from enum import StrEnum
from typing import Any
from uuid import UUID

import rfc8785

from immune.domain.events import OutcomeKind
from immune.domain.ids import validate_run_id
from immune.domain.time import ensure_utc, format_utc

SCALE = Decimal("0.000001")
ZERO = Decimal("0")
ONE = Decimal("1")
_DECIMAL_PATTERN = re.compile(r"^-?[0-9]+(?:\.[0-9]{1,12})?$")


class LearningMode(StrEnum):
    FROZEN = "frozen"
    LEARNING = "learning"


class CreditRole(StrEnum):
    HIGHEST_PI = "highest_pi"
    CONTRIBUTOR = "contributor"


class CreditKind(StrEnum):
    TP = "tp"
    FP = "fp"
    EXCLUDED = "excluded"


class CheckpointStatus(StrEnum):
    PENDING = "pending"
    COMPLETED = "completed"
    SKIPPED = "skipped"
    FAILED = "failed"


class CandidateDecision(StrEnum):
    PROMOTED = "promoted"
    REJECTED = "rejected"
    SKIPPED = "skipped"


class CandidateReason(StrEnum):
    PASSED = "passed"
    LOW_SUPPORT = "low_support"
    FITNESS_MARGIN = "fitness_margin"
    FALSE_POSITIVE_BUDGET = "false_positive_budget"
    COMPUTE_CAP = "compute_cap"
    NO_ACTIVE_ARTIFACT = "no_active_artifact"
    FAMILY_RETIRED = "family_retired"
    DISABLED = "disabled"


class AuditSampleStatus(StrEnum):
    PENDING = "pending"
    COMPLETED = "completed"
    CENSORED = "censored"


class FamilyState(StrEnum):
    ACTIVE = "active"
    RETIRED = "retired"


class RetirementAction(StrEnum):
    RETIRE = "retire"
    REINSTATE = "reinstate"


class LearningReason(StrEnum):
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    INCONCLUSIVE = "inconclusive"
    DUPLICATE = "duplicate"
    SUPERSEDED = "superseded"
    UNATTRIBUTED = "unattributed"
    LATE_LABEL = "late_label"
    MEMORY_RECURRENCE = "memory_recurrence"
    SHUFFLED_LABELS = "shuffled_labels"


ACCEPTED_LABEL_SOURCES = frozenset({"human", "sim_operator"})
REJECTED_LABEL_SOURCES = frozenset({"sim_truth_eval"})
EXCLUDED_OUTCOMES = frozenset(
    {OutcomeKind.INCONCLUSIVE, OutcomeKind.DUPLICATE, OutcomeKind.SUPERSEDED}
)


# ---------------------------------------------------------------------------
# Canonical helpers
# ---------------------------------------------------------------------------


def _decimal(value: object, *, name: str) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{name} must be a decimal string") from exc
    if not parsed.is_finite():
        raise ValueError(f"{name} must be finite")
    return parsed


def _quantized(value: object, *, name: str, places: int = 6) -> Decimal:
    quantum = Decimal(1).scaleb(-places)
    return _decimal(value, name=name).quantize(quantum, rounding=ROUND_HALF_EVEN)


def _probability(value: object, *, name: str) -> Decimal:
    parsed = _quantized(value, name=name)
    if parsed < ZERO or parsed > ONE:
        raise ValueError(f"{name} must be in [0, 1]")
    return parsed


def _int(value: object, *, name: str, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}")
    return value


def _text(value: object, *, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _jsonable(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        raise ValueError("floats cannot appear in canonical learning records")
    if isinstance(value, Decimal):
        return f"{value:f}"
    if isinstance(value, datetime):
        return format_utc(value)
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, StrEnum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    raise ValueError(f"unsupported canonical value: {type(value).__name__}")


def canonical_hash(value: Any) -> str:
    """SHA-256 over RFC 8785 canonical JSON."""
    return hashlib.sha256(rfc8785.dumps(_jsonable(value))).hexdigest()


def _canonical_decimal(value: Decimal) -> str:
    return f"{value:f}"


# ---------------------------------------------------------------------------
# Policy
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FitnessPolicy:
    prior_tp: int = 1
    prior_fp: int = 1
    cost_prior_cents: int = 10_000
    min_support: int = 20
    attribution: str = "highest_pi"
    excluded_outcomes: tuple[str, ...] = ("inconclusive", "duplicate", "superseded")

    def __post_init__(self) -> None:
        _int(self.prior_tp, name="prior_tp", minimum=1)
        _int(self.prior_fp, name="prior_fp", minimum=1)
        _int(self.cost_prior_cents, name="cost_prior_cents", minimum=1)
        _int(self.min_support, name="min_support", minimum=1)
        if self.attribution != "highest_pi":
            raise ValueError("unsupported attribution rule")

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> FitnessPolicy:
        return cls(
            prior_tp=int(raw.get("prior_tp", 1)),
            prior_fp=int(raw.get("prior_fp", 1)),
            cost_prior_cents=int(raw.get("cost_prior_cents", 10_000)),
            min_support=int(raw.get("min_support", 20)),
            attribution=str(raw.get("attribution", "highest_pi")),
            excluded_outcomes=tuple(
                str(value)
                for value in raw.get(
                    "excluded_outcomes", ["inconclusive", "duplicate", "superseded"]
                )
            ),
        )

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "prior_tp": self.prior_tp,
            "prior_fp": self.prior_fp,
            "cost_prior_cents": self.cost_prior_cents,
            "min_support": self.min_support,
            "attribution": self.attribution,
            "excluded_outcomes": list(self.excluded_outcomes),
        }


@dataclass(frozen=True, slots=True)
class MemoryPolicy:
    enabled: bool = True
    recurrence_hits: int = 3
    severity_uplift_max: Decimal = Decimal("0.15")
    severity_uplift_step: Decimal = Decimal("0.05")
    prefill_action: str = "L2_count"
    prefill_level: str = "L2"

    def __post_init__(self) -> None:
        _int(self.recurrence_hits, name="recurrence_hits", minimum=1)
        _probability(self.severity_uplift_max, name="severity_uplift_max")
        _probability(self.severity_uplift_step, name="severity_uplift_step")
        if self.prefill_action not in {
            "L1_observe",
            "L2_count",
            "L3_quarantine",
            "L4_freeze",
        }:
            raise ValueError("unsupported prefill action")
        if self.prefill_level not in {"L1", "L2", "L3", "L4"}:
            raise ValueError("unsupported prefill level")

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> MemoryPolicy:
        return cls(
            enabled=bool(raw.get("enabled", True)),
            recurrence_hits=int(raw.get("recurrence_hits", 3)),
            severity_uplift_max=_probability(
                raw.get("severity_uplift_max", "0.15"), name="severity_uplift_max"
            ),
            severity_uplift_step=_probability(
                raw.get("severity_uplift_step", "0.05"), name="severity_uplift_step"
            ),
            prefill_action=str(raw.get("prefill_action", "L2_count")),
            prefill_level=str(raw.get("prefill_level", "L2")),
        )

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "recurrence_hits": self.recurrence_hits,
            "severity_uplift_max": _canonical_decimal(self.severity_uplift_max),
            "severity_uplift_step": _canonical_decimal(self.severity_uplift_step),
            "prefill_action": self.prefill_action,
            "prefill_level": self.prefill_level,
        }


@dataclass(frozen=True, slots=True)
class RetirementPolicy:
    min_evaluations: int = 100
    precision_floor: Decimal = Decimal("0.50")
    sustained_days: int = 7

    def __post_init__(self) -> None:
        _int(self.min_evaluations, name="min_evaluations", minimum=1)
        _probability(self.precision_floor, name="precision_floor")
        _int(self.sustained_days, name="sustained_days", minimum=1)

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> RetirementPolicy:
        return cls(
            min_evaluations=int(raw.get("min_evaluations", 100)),
            precision_floor=_probability(
                raw.get("precision_floor", "0.50"), name="precision_floor"
            ),
            sustained_days=int(raw.get("sustained_days", 7)),
        )

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "min_evaluations": self.min_evaluations,
            "precision_floor": _canonical_decimal(self.precision_floor),
            "sustained_days": self.sustained_days,
        }


@dataclass(frozen=True, slots=True)
class CheckpointPolicy:
    day_boundary_utc: str = "00:00"
    window_days: int = 7
    candidate_families: tuple[str, ...] = (
        "residual_z",
        "poisson_residual",
        "dwell_sequence",
    )
    threshold_jitter_pct: Decimal = Decimal("0.05")
    seed: int = 17
    min_support: int = 30
    fitness_margin: Decimal = Decimal("0.02")
    max_false_positive_rate: Decimal = Decimal("0.10")
    max_candidates: int = 8
    compute_cap_seconds: Decimal = Decimal("30")
    retirement: RetirementPolicy = field(default_factory=RetirementPolicy)

    def __post_init__(self) -> None:
        boundary = time.fromisoformat(self.day_boundary_utc)
        if boundary.tzinfo is not None:
            raise ValueError("day boundary must be a naive UTC time")
        _int(self.window_days, name="window_days", minimum=1)
        _probability(self.threshold_jitter_pct, name="threshold_jitter_pct")
        _int(self.seed, name="seed")
        _int(self.min_support, name="min_support", minimum=1)
        _probability(self.fitness_margin, name="fitness_margin")
        _probability(self.max_false_positive_rate, name="max_false_positive_rate")
        _int(self.max_candidates, name="max_candidates", minimum=1)
        if self.compute_cap_seconds <= ZERO:
            raise ValueError("compute_cap_seconds must be positive")
        if not self.candidate_families:
            raise ValueError("candidate_families must be non-empty")

    @property
    def boundary_time(self) -> time:
        return time.fromisoformat(self.day_boundary_utc)

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> CheckpointPolicy:
        retirement = RetirementPolicy.from_mapping(dict(raw.get("retirement", {})))
        return cls(
            day_boundary_utc=str(raw.get("day_boundary_utc", "00:00")),
            window_days=int(raw.get("window_days", 7)),
            candidate_families=tuple(
                str(value)
                for value in raw.get(
                    "candidate_families", ["residual_z", "poisson_residual", "dwell_sequence"]
                )
            ),
            threshold_jitter_pct=_probability(
                raw.get("threshold_jitter_pct", "0.05"), name="threshold_jitter_pct"
            ),
            seed=int(raw.get("seed", 17)),
            min_support=int(raw.get("min_support", 30)),
            fitness_margin=_probability(raw.get("fitness_margin", "0.02"), name="fitness_margin"),
            max_false_positive_rate=_probability(
                raw.get("max_false_positive_rate", "0.10"),
                name="max_false_positive_rate",
            ),
            max_candidates=int(raw.get("max_candidates", 8)),
            compute_cap_seconds=_decimal(
                raw.get("compute_cap_seconds", "30"), name="compute_cap_seconds"
            ),
            retirement=retirement,
        )

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "day_boundary_utc": self.day_boundary_utc,
            "window_days": self.window_days,
            "candidate_families": list(self.candidate_families),
            "threshold_jitter_pct": _canonical_decimal(self.threshold_jitter_pct),
            "seed": self.seed,
            "min_support": self.min_support,
            "fitness_margin": _canonical_decimal(self.fitness_margin),
            "max_false_positive_rate": _canonical_decimal(self.max_false_positive_rate),
            "max_candidates": self.max_candidates,
            "compute_cap_seconds": _canonical_decimal(self.compute_cap_seconds),
            "retirement": self.retirement.canonical_dict(),
        }


@dataclass(frozen=True, slots=True)
class AuditPolicy:
    minutes_per_count: int = 5
    strata: tuple[str, ...] = (
        "value_bucket",
        "zone_risk",
        "confidence_bucket",
        "archetype_family",
    )
    min_per_stratum: int = 1
    bootstrap_resamples: int = 2000
    seed: int = 17
    owner_role: str = "controller"

    def __post_init__(self) -> None:
        _int(self.minutes_per_count, name="minutes_per_count", minimum=1)
        _int(self.min_per_stratum, name="min_per_stratum", minimum=1)
        _int(self.bootstrap_resamples, name="bootstrap_resamples", minimum=100)
        _int(self.seed, name="seed")
        _text(self.owner_role, name="owner_role")

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> AuditPolicy:
        return cls(
            minutes_per_count=int(raw.get("minutes_per_count", 5)),
            strata=tuple(
                str(value)
                for value in raw.get(
                    "strata",
                    ["value_bucket", "zone_risk", "confidence_bucket", "archetype_family"],
                )
            ),
            min_per_stratum=int(raw.get("min_per_stratum", 1)),
            bootstrap_resamples=int(raw.get("bootstrap_resamples", 2000)),
            seed=int(raw.get("seed", 17)),
            owner_role=str(raw.get("owner_role", "controller")),
        )

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "minutes_per_count": self.minutes_per_count,
            "strata": list(self.strata),
            "min_per_stratum": self.min_per_stratum,
            "bootstrap_resamples": self.bootstrap_resamples,
            "seed": self.seed,
            "owner_role": self.owner_role,
        }


@dataclass(frozen=True, slots=True)
class LabelPolicy:
    sources: tuple[str, ...] = ("human", "sim_operator")
    reject: tuple[str, ...] = ("sim_truth_eval",)

    def __post_init__(self) -> None:
        if set(self.sources) - ACCEPTED_LABEL_SOURCES:
            raise ValueError("unsupported label source")
        if set(self.reject) != REJECTED_LABEL_SOURCES:
            raise ValueError("the truth source must be rejected")

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> LabelPolicy:
        return cls(
            sources=tuple(str(value) for value in raw.get("sources", ["human", "sim_operator"])),
            reject=tuple(str(value) for value in raw.get("reject", ["sim_truth_eval"])),
        )

    def canonical_dict(self) -> dict[str, Any]:
        return {"sources": list(self.sources), "reject": list(self.reject)}


@dataclass(frozen=True, slots=True)
class LearningPolicy:
    version: str
    policy_version: str
    mode: LearningMode
    fitness: FitnessPolicy
    memory: MemoryPolicy
    checkpoint: CheckpointPolicy
    audit: AuditPolicy
    labels: LabelPolicy
    config_hash: str = ""

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> LearningPolicy:
        if str(raw.get("version")) != "learning.v1":
            raise ValueError("unsupported learning policy version")
        return cls(
            version=str(raw["version"]),
            policy_version=str(raw["policy_version"]),
            mode=LearningMode(str(raw.get("mode", "frozen"))),
            fitness=FitnessPolicy.from_mapping(dict(raw.get("fitness", {}))),
            memory=MemoryPolicy.from_mapping(dict(raw.get("memory", {}))),
            checkpoint=CheckpointPolicy.from_mapping(dict(raw.get("checkpoint", {}))),
            audit=AuditPolicy.from_mapping(dict(raw.get("audit", {}))),
            labels=LabelPolicy.from_mapping(dict(raw.get("labels", {}))),
        )

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "policy_version": self.policy_version,
            "mode": self.mode.value,
            "fitness": self.fitness.canonical_dict(),
            "memory": self.memory.canonical_dict(),
            "checkpoint": self.checkpoint.canonical_dict(),
            "audit": self.audit.canonical_dict(),
            "labels": self.labels.canonical_dict(),
        }

    def with_mode(self, mode: LearningMode) -> LearningPolicy:
        return replace(self, mode=mode)

    def validate_source(self, source: str) -> None:
        if source in self.labels.reject or source not in self.labels.sources:
            raise ValueError("label source must be human or sim_operator")


# ---------------------------------------------------------------------------
# Attribution and fitness
# ---------------------------------------------------------------------------


def count_fitness(
    tp: int,
    fp: int,
    *,
    prior_tp: int = 1,
    prior_fp: int = 1,
) -> Decimal:
    """Beta-smoothed count fitness: ``(TP + prior_tp) / (TP + FP + priors)``."""
    _int(tp, name="tp")
    _int(fp, name="fp")
    _int(prior_tp, name="prior_tp", minimum=1)
    _int(prior_fp, name="prior_fp", minimum=1)
    denominator = tp + fp + prior_tp + prior_fp
    return (Decimal(tp + prior_tp) / Decimal(denominator)).quantize(SCALE, rounding=ROUND_HALF_EVEN)


def cost_fitness(
    value_tp_cents: int,
    value_fp_cents: int,
    *,
    prior_cents: int = 10_000,
) -> Decimal:
    """Cost-weighted fitness: ``(value_tp + prior) / (value_tp + value_fp + prior)``."""
    _int(value_tp_cents, name="value_tp_cents")
    _int(value_fp_cents, name="value_fp_cents")
    _int(prior_cents, name="prior_cents", minimum=1)
    denominator = value_tp_cents + value_fp_cents + prior_cents
    return (Decimal(value_tp_cents + prior_cents) / Decimal(denominator)).quantize(
        SCALE, rounding=ROUND_HALF_EVEN
    )


@dataclass(frozen=True, slots=True)
class Contributor:
    """One evidence contribution to a case label, without any identity."""

    family: str
    artifact_id: str
    alarm_id: UUID | None
    probability: Decimal
    score: Decimal | None = None

    def __post_init__(self) -> None:
        _text(self.family, name="family")
        _text(self.artifact_id, name="artifact_id")
        _probability(self.probability, name="probability")

    def order_key(self) -> tuple[Decimal, str, str]:
        return (
            self.probability,
            self.family,
            str(self.alarm_id) if self.alarm_id is not None else "",
        )


@dataclass(frozen=True, slots=True)
class CreditAward:
    family: str
    artifact_id: str
    role: CreditRole
    probability: Decimal
    outcome: OutcomeKind
    credit_kind: CreditKind
    weight: Decimal

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "family": self.family,
            "artifact_id": self.artifact_id,
            "role": self.role.value,
            "probability": _canonical_decimal(self.probability),
            "outcome": self.outcome.value,
            "credit_kind": self.credit_kind.value,
            "weight": _canonical_decimal(self.weight),
        }


def credit_kind_for(outcome: OutcomeKind) -> CreditKind:
    if outcome is OutcomeKind.CONFIRMED:
        return CreditKind.TP
    if outcome is OutcomeKind.REJECTED:
        return CreditKind.FP
    return CreditKind.EXCLUDED


def attribute_credits(
    contributors: Sequence[Contributor], outcome: OutcomeKind
) -> tuple[CreditAward, ...]:
    """Attribute one label to the highest-π contributor.

    Ordering is ``(probability DESC, detector_family ASC, alarm_id ASC)``. Every other
    contributor is recorded with role ``contributor`` and receives no fitness credit.
    """
    if not contributors:
        return ()
    # Sort explicitly with negated probability: reverse sorting a tuple would also reverse
    # the ascending family and alarm tie-breaks.
    ordered = sorted(
        contributors,
        key=lambda item: (
            -item.probability,
            item.family,
            str(item.alarm_id) if item.alarm_id is not None else "",
        ),
    )
    winner = ordered[0]
    kind = credit_kind_for(outcome)
    awards = [
        CreditAward(
            family=winner.family,
            artifact_id=winner.artifact_id,
            role=CreditRole.HIGHEST_PI,
            probability=winner.probability,
            outcome=outcome,
            credit_kind=kind,
            weight=ONE,
        )
    ]
    for contributor in ordered[1:]:
        awards.append(
            CreditAward(
                family=contributor.family,
                artifact_id=contributor.artifact_id,
                role=CreditRole.CONTRIBUTOR,
                probability=contributor.probability,
                outcome=outcome,
                credit_kind=kind,
                weight=ZERO,
            )
        )
    return tuple(awards)


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FitnessRecord:
    run_id: str
    family: str
    artifact_id: str
    tp: int = 0
    fp: int = 0
    excluded_inconclusive: int = 0
    excluded_duplicate: int = 0
    excluded_superseded: int = 0
    value_tp_cents: int = 0
    value_fp_cents: int = 0
    last_label_at: datetime | None = None
    version: int = 1

    def __post_init__(self) -> None:
        validate_run_id(self.run_id)
        _text(self.family, name="family")
        _text(self.artifact_id, name="artifact_id")
        for name in (
            "tp",
            "fp",
            "excluded_inconclusive",
            "excluded_duplicate",
            "excluded_superseded",
            "value_tp_cents",
            "value_fp_cents",
        ):
            _int(getattr(self, name), name=name)
        _int(self.version, name="version", minimum=1)
        if self.last_label_at is not None:
            ensure_utc(self.last_label_at)

    @property
    def support(self) -> int:
        return self.tp + self.fp

    @property
    def excluded(self) -> int:
        return self.excluded_inconclusive + self.excluded_duplicate + self.excluded_superseded

    def fitness(self, policy: FitnessPolicy) -> Decimal:
        return count_fitness(self.tp, self.fp, prior_tp=policy.prior_tp, prior_fp=policy.prior_fp)

    def cost_fitness(self, policy: FitnessPolicy) -> Decimal:
        return cost_fitness(
            self.value_tp_cents,
            self.value_fp_cents,
            prior_cents=policy.cost_prior_cents,
        )

    def with_credit(
        self,
        award: CreditAward,
        *,
        value_at_risk_cents: int,
        false_positive_cents: int,
        at: datetime,
    ) -> FitnessRecord:
        if award.role is not CreditRole.HIGHEST_PI:
            return self
        ensure_utc(at)
        if award.credit_kind is CreditKind.TP:
            return replace(
                self,
                tp=self.tp + 1,
                value_tp_cents=self.value_tp_cents + value_at_risk_cents,
                last_label_at=at,
            )
        if award.credit_kind is CreditKind.FP:
            return replace(
                self,
                fp=self.fp + 1,
                value_fp_cents=self.value_fp_cents + false_positive_cents,
                last_label_at=at,
            )
        field_name = {
            OutcomeKind.INCONCLUSIVE: "excluded_inconclusive",
            OutcomeKind.DUPLICATE: "excluded_duplicate",
            OutcomeKind.SUPERSEDED: "excluded_superseded",
        }.get(award.outcome)
        if field_name is None:
            return self
        return replace(
            self,
            **{field_name: getattr(self, field_name) + 1, "last_label_at": at},
        )

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "family": self.family,
            "artifact_id": self.artifact_id,
            "tp": self.tp,
            "fp": self.fp,
            "excluded_inconclusive": self.excluded_inconclusive,
            "excluded_duplicate": self.excluded_duplicate,
            "excluded_superseded": self.excluded_superseded,
            "value_tp_cents": self.value_tp_cents,
            "value_fp_cents": self.value_fp_cents,
            "support": self.support,
            "version": self.version,
        }


@dataclass(frozen=True, slots=True)
class CreditRecord:
    credit_id: UUID
    run_id: str
    case_id: UUID
    outcome_id: UUID
    family: str
    artifact_id: str
    role: CreditRole
    probability: Decimal
    score: Decimal | None
    outcome: OutcomeKind
    credit_kind: CreditKind
    weight: Decimal
    attribution_rule: str
    recorded_at: datetime
    value_at_risk_cents: int = 0
    false_positive_cents: int = 0

    def __post_init__(self) -> None:
        validate_run_id(self.run_id)
        _text(self.family, name="family")
        _text(self.artifact_id, name="artifact_id")
        _probability(self.probability, name="probability")
        _probability(self.weight, name="weight")
        _int(self.value_at_risk_cents, name="value_at_risk_cents")
        _int(self.false_positive_cents, name="false_positive_cents")
        ensure_utc(self.recorded_at)

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "credit_id": str(self.credit_id),
            "run_id": self.run_id,
            "case_id": str(self.case_id),
            "outcome_id": str(self.outcome_id),
            "family": self.family,
            "artifact_id": self.artifact_id,
            "role": self.role.value,
            "probability": _canonical_decimal(self.probability),
            "score": _canonical_decimal(self.score) if self.score is not None else None,
            "outcome": self.outcome.value,
            "credit_kind": self.credit_kind.value,
            "weight": _canonical_decimal(self.weight),
            "attribution_rule": self.attribution_rule,
            "recorded_at": format_utc(self.recorded_at),
            "value_at_risk_cents": self.value_at_risk_cents,
            "false_positive_cents": self.false_positive_cents,
        }


@dataclass(frozen=True, slots=True)
class MemoryKey:
    run_id: str
    archetype_family: str
    sku_family: str
    zone_key: str
    shift_type: str
    detector_family: str = "unknown"

    def __post_init__(self) -> None:
        validate_run_id(self.run_id)
        for name in (
            "archetype_family",
            "sku_family",
            "zone_key",
            "shift_type",
            "detector_family",
        ):
            _text(getattr(self, name), name=name)

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "archetype_family": self.archetype_family,
            "sku_family": self.sku_family,
            "zone_key": self.zone_key,
            "shift_type": self.shift_type,
            "detector_family": self.detector_family,
        }

    def key_string(self) -> str:
        return "|".join(
            (
                self.run_id,
                self.archetype_family,
                self.sku_family,
                self.zone_key,
                self.shift_type,
                self.detector_family,
            )
        )


@dataclass(frozen=True, slots=True)
class SignatureMemoryRecord:
    key: MemoryKey
    hit_count: int = 0
    last_outcome: OutcomeKind | None = None
    last_outcome_at: datetime | None = None
    last_outcome_id: UUID | None = None
    last_case_id: UUID | None = None
    prefill_action: str | None = None
    prefill_level: str | None = None
    severity_uplift: Decimal = ZERO
    version: int = 1

    def __post_init__(self) -> None:
        _int(self.hit_count, name="hit_count")
        _int(self.version, name="version", minimum=1)
        _probability(self.severity_uplift, name="severity_uplift")
        for value in (self.last_outcome_at,):
            if value is not None:
                ensure_utc(value)

    def is_newer(self, at: datetime, outcome_id: UUID | None) -> bool:
        if self.last_outcome_at is None:
            return True
        if at > self.last_outcome_at:
            return True
        if at < self.last_outcome_at:
            return False
        if self.last_outcome_id is None:
            return True
        if outcome_id is None:
            return False
        return str(outcome_id) > str(self.last_outcome_id)

    def canonical_dict(self) -> dict[str, Any]:
        body = self.key.canonical_dict()
        body.update(
            {
                "hit_count": self.hit_count,
                "last_outcome": self.last_outcome.value if self.last_outcome else None,
                "last_outcome_at": (
                    format_utc(self.last_outcome_at) if self.last_outcome_at else None
                ),
                "last_case_id": str(self.last_case_id) if self.last_case_id else None,
                "prefill_action": self.prefill_action,
                "prefill_level": self.prefill_level,
                "severity_uplift": _canonical_decimal(self.severity_uplift),
                "version": self.version,
            }
        )
        return body


@dataclass(frozen=True, slots=True)
class MemoryApplication:
    hits: int
    severity_uplift: Decimal
    prefill_action: str
    prefill_level: str

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "hits": self.hits,
            "severity_uplift": _canonical_decimal(self.severity_uplift),
            "prefill_action": self.prefill_action,
            "prefill_level": self.prefill_level,
        }


@dataclass(frozen=True, slots=True)
class CalibrationStat:
    run_id: str
    family: str
    artifact_id: str
    bin_index: int
    lower: Decimal
    upper: Decimal
    positives: int = 0
    negatives: int = 0
    version: int = 1

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "family": self.family,
            "artifact_id": self.artifact_id,
            "bin_index": self.bin_index,
            "lower": _canonical_decimal(self.lower),
            "upper": _canonical_decimal(self.upper),
            "positives": self.positives,
            "negatives": self.negatives,
            "version": self.version,
        }


@dataclass(frozen=True, slots=True)
class AuditStratum:
    value_bucket: str
    zone_risk: str
    confidence_bucket: str
    archetype_family: str

    def key(self) -> str:
        return "|".join(
            (
                self.value_bucket,
                self.zone_risk,
                self.confidence_bucket,
                self.archetype_family,
            )
        )

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "value_bucket": self.value_bucket,
            "zone_risk": self.zone_risk,
            "confidence_bucket": self.confidence_bucket,
            "archetype_family": self.archetype_family,
        }


@dataclass(frozen=True, slots=True)
class AuditFrameLocation:
    gtin: str
    location_key: str
    zone_key: str
    value_bucket: str
    zone_risk: str
    confidence_bucket: str
    archetype_family: str = "unflagged"

    def stratum(self) -> AuditStratum:
        return AuditStratum(
            value_bucket=self.value_bucket,
            zone_risk=self.zone_risk,
            confidence_bucket=self.confidence_bucket,
            archetype_family=self.archetype_family,
        )


@dataclass(frozen=True, slots=True)
class AuditSampleRecord:
    sample_id: UUID
    run_id: str
    shift_key: str
    stratum: AuditStratum
    gtin: str
    location_key: str
    zone_key: str
    selection_probability: Decimal
    selected_at: datetime
    due_at: datetime
    status: AuditSampleStatus = AuditSampleStatus.PENDING
    owner_role: str = "controller"
    label_id: UUID | None = None
    frame_size: int = 1

    def __post_init__(self) -> None:
        validate_run_id(self.run_id)
        _probability(self.selection_probability, name="selection_probability")
        ensure_utc(self.selected_at)
        ensure_utc(self.due_at)
        _int(self.frame_size, name="frame_size", minimum=1)

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "sample_id": str(self.sample_id),
            "run_id": self.run_id,
            "shift_key": self.shift_key,
            "stratum": self.stratum.canonical_dict(),
            "gtin": self.gtin,
            "location_key": self.location_key,
            "zone_key": self.zone_key,
            "selection_probability": _canonical_decimal(self.selection_probability),
            "selected_at": format_utc(self.selected_at),
            "due_at": format_utc(self.due_at),
            "status": self.status.value,
            "owner_role": self.owner_role,
            "frame_size": self.frame_size,
        }


@dataclass(frozen=True, slots=True)
class AuditLabelRecord:
    label_id: UUID
    sample_id: UUID
    run_id: str
    outcome: OutcomeKind
    source: str
    stratum: AuditStratum
    selection_probability: Decimal
    recorded_at: datetime

    def __post_init__(self) -> None:
        validate_run_id(self.run_id)
        _probability(self.selection_probability, name="selection_probability")
        ensure_utc(self.recorded_at)
        if self.source in REJECTED_LABEL_SOURCES or self.source not in ACCEPTED_LABEL_SOURCES:
            raise ValueError("audit label source must be human or sim_operator")
        if self.outcome is OutcomeKind.DUPLICATE:
            raise ValueError("audit labels cannot be duplicate outcomes")

    @property
    def indicator(self) -> int | None:
        if self.outcome is OutcomeKind.CONFIRMED:
            return 1
        if self.outcome is OutcomeKind.REJECTED:
            return 0
        return None

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "label_id": str(self.label_id),
            "sample_id": str(self.sample_id),
            "run_id": self.run_id,
            "outcome": self.outcome.value,
            "source": self.source,
            "stratum": self.stratum.canonical_dict(),
            "selection_probability": _canonical_decimal(self.selection_probability),
            "recorded_at": format_utc(self.recorded_at),
        }


@dataclass(frozen=True, slots=True)
class IPWEstimate:
    frame_size: int
    selected: int
    labelled: int
    censored: int
    detected_true_positives: int
    estimated_true_positives: Decimal | None
    recall: Decimal | None
    recall_lower: Decimal | None
    recall_upper: Decimal | None
    weighted_brier: Decimal | None
    effective_sample_size: Decimal
    strata: tuple[Mapping[str, Any], ...] = ()
    zero_probability_strata: tuple[str, ...] = ()
    reason: str | None = None

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "frame_size": self.frame_size,
            "selected": self.selected,
            "labelled": self.labelled,
            "censored": self.censored,
            "detected_true_positives": self.detected_true_positives,
            "estimated_true_positives": (
                _canonical_decimal(self.estimated_true_positives)
                if self.estimated_true_positives is not None
                else None
            ),
            "recall": _canonical_decimal(self.recall) if self.recall is not None else None,
            "recall_lower": (
                _canonical_decimal(self.recall_lower) if self.recall_lower is not None else None
            ),
            "recall_upper": (
                _canonical_decimal(self.recall_upper) if self.recall_upper is not None else None
            ),
            "weighted_brier": (
                _canonical_decimal(self.weighted_brier) if self.weighted_brier is not None else None
            ),
            "effective_sample_size": _canonical_decimal(self.effective_sample_size),
            "strata": [dict(row) for row in self.strata],
            "zero_probability_strata": list(self.zero_probability_strata),
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class CandidateMutation:
    family: str
    base_artifact_id: str
    candidate_artifact_id: str
    threshold: Decimal
    delta: Decimal
    seed: int

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "family": self.family,
            "base_artifact_id": self.base_artifact_id,
            "candidate_artifact_id": self.candidate_artifact_id,
            "threshold": _canonical_decimal(self.threshold),
            "delta": _canonical_decimal(self.delta),
            "seed": self.seed,
        }


@dataclass(frozen=True, slots=True)
class CandidateRecord:
    candidate_id: UUID
    checkpoint_id: UUID
    run_id: str
    family: str
    base_artifact_id: str
    candidate_artifact_id: str
    mutation: Mapping[str, Any]
    seed: int
    support: int
    fitness: Decimal
    cost_fitness: Decimal
    false_positive_rate: Decimal
    compute_seconds: Decimal
    decision: CandidateDecision
    reason_code: CandidateReason

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": str(self.candidate_id),
            "checkpoint_id": str(self.checkpoint_id),
            "run_id": self.run_id,
            "family": self.family,
            "base_artifact_id": self.base_artifact_id,
            "candidate_artifact_id": self.candidate_artifact_id,
            "mutation": dict(self.mutation),
            "seed": self.seed,
            "support": self.support,
            "fitness": _canonical_decimal(self.fitness),
            "cost_fitness": _canonical_decimal(self.cost_fitness),
            "false_positive_rate": _canonical_decimal(self.false_positive_rate),
            # Compute time is measured for the report but excluded from the identity: a
            # resumed checkpoint must produce the same candidate ID and decision.
            "decision": self.decision.value,
            "reason_code": self.reason_code.value,
        }


@dataclass(frozen=True, slots=True)
class CheckpointRecord:
    checkpoint_id: UUID
    run_id: str
    simulated_day: date
    status: CheckpointStatus
    window_start: datetime
    window_end: datetime
    seed: int
    config_hash: str
    policy_version: str
    candidates_evaluated: int = 0
    summary: Mapping[str, Any] = field(default_factory=dict)
    created_at: datetime | None = None
    completed_at: datetime | None = None
    failure_reason: str | None = None

    def __post_init__(self) -> None:
        validate_run_id(self.run_id)
        ensure_utc(self.window_start)
        ensure_utc(self.window_end)
        if self.window_end <= self.window_start:
            raise ValueError("checkpoint window end must be after start")
        for value in (self.created_at, self.completed_at):
            if value is not None:
                ensure_utc(value)

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "checkpoint_id": str(self.checkpoint_id),
            "run_id": self.run_id,
            "simulated_day": self.simulated_day.isoformat(),
            "status": self.status.value,
            "window_start": format_utc(self.window_start),
            "window_end": format_utc(self.window_end),
            "seed": self.seed,
            "config_hash": self.config_hash,
            "policy_version": self.policy_version,
            "candidates_evaluated": self.candidates_evaluated,
            "summary": _jsonable(dict(self.summary)),
            "failure_reason": self.failure_reason,
        }


@dataclass(frozen=True, slots=True)
class FamilyStateRecord:
    run_id: str
    family: str
    state: FamilyState = FamilyState.ACTIVE
    active_artifact_id: str | None = None
    precision: Decimal | None = None
    evaluations: int = 0
    reason: str | None = None
    updated_at: datetime | None = None
    version: int = 1

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "family": self.family,
            "state": self.state.value,
            "active_artifact_id": self.active_artifact_id,
            "precision": (
                _canonical_decimal(self.precision) if self.precision is not None else None
            ),
            "evaluations": self.evaluations,
            "reason": self.reason,
            "version": self.version,
        }


@dataclass(frozen=True, slots=True)
class RetirementRecord:
    retirement_id: UUID
    run_id: str
    family: str
    action: RetirementAction
    reason: str
    actor_role: str
    created_at: datetime

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "retirement_id": str(self.retirement_id),
            "run_id": self.run_id,
            "family": self.family,
            "action": self.action.value,
            "reason": self.reason,
            "actor_role": self.actor_role,
            "created_at": format_utc(self.created_at),
        }


__all__ = [
    "ACCEPTED_LABEL_SOURCES",
    "EXCLUDED_OUTCOMES",
    "REJECTED_LABEL_SOURCES",
    "AuditFrameLocation",
    "AuditLabelRecord",
    "AuditPolicy",
    "AuditSampleRecord",
    "AuditSampleStatus",
    "AuditStratum",
    "CalibrationStat",
    "CandidateDecision",
    "CandidateMutation",
    "CandidateReason",
    "CandidateRecord",
    "CheckpointPolicy",
    "CheckpointRecord",
    "CheckpointStatus",
    "Contributor",
    "CreditAward",
    "CreditKind",
    "CreditRecord",
    "CreditRole",
    "FamilyState",
    "FamilyStateRecord",
    "FitnessPolicy",
    "FitnessRecord",
    "IPWEstimate",
    "LabelPolicy",
    "LearningMode",
    "LearningPolicy",
    "LearningReason",
    "MemoryApplication",
    "MemoryKey",
    "MemoryPolicy",
    "RetirementAction",
    "RetirementPolicy",
    "RetirementRecord",
    "SignatureMemoryRecord",
    "attribute_credits",
    "canonical_hash",
    "cost_fitness",
    "count_fitness",
    "credit_kind_for",
]
