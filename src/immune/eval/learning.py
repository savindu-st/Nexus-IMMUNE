"""Phase 6 learning evaluation and pre-registered protocol.

This module joins truth only after labels have been simulated and learning decisions have
been recorded. The learning application/memory modules never import it.

The demo evaluation reports detection precision/recall unchanged by construction (learning
does not retrain detectors in Phase 6), plus label-policy, fitness, memory, censoring, audit
coverage and IPW diagnostics. Negative or zero-lift results are published unchanged.
"""

from __future__ import annotations

import hashlib
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path
from typing import Any

import yaml

from immune.application.canonical import canonical_json, sha256_hex
from immune.application.learning_config import DEFAULT_LEARNING_PROTOCOL
from immune.domain.events import OutcomeKind
from immune.domain.learning import (
    AuditFrameLocation,
    AuditPolicy,
    LearningPolicy,
    count_fitness,
)
from immune.eval.detection import DetectionEvaluation
from immune.eval.splits import (
    HoldoutSealedError,
    assert_evaluable,
    open_learning_holdout,
)
from immune.memory.audit import (
    AuditObservation,
    audit_budget_samples,
    ipw_estimate,
    plan_audits,
)

ZERO = Decimal("0")
ONE = Decimal("1")
QUANTUM = Decimal("0.000001")


def _decimal(value: object, *, name: str) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except ArithmeticError as exc:
        raise ValueError(f"{name} must be a decimal string") from exc
    if not parsed.is_finite():
        raise ValueError(f"{name} must be finite")
    return parsed


@dataclass(frozen=True, slots=True)
class LearningProtocol:
    version: str
    split: str
    primary_metric: str
    success_margin: Decimal
    label_delay_minutes: tuple[int, int]
    missing_label_rate: Decimal
    false_confirm_rate: Decimal
    false_reject_rate: Decimal
    audit_budget_sweep: tuple[Decimal, ...]
    bootstrap_seed: int
    bootstrap_resamples: int
    censor_open_cases: bool
    negative_control: str
    detection_holdout: str

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> LearningProtocol:
        if str(raw.get("version")) != "learning-protocol.v1":
            raise ValueError("unsupported learning protocol version")
        delay = tuple(int(value) for value in raw.get("label_delay_minutes", [15, 1440]))
        if len(delay) != 2 or delay[0] > delay[1]:
            raise ValueError("label_delay_minutes must be an increasing pair")
        protocol = cls(
            version=str(raw["version"]),
            split=str(raw["split"]),
            primary_metric=str(raw["primary_metric"]),
            success_margin=_decimal(raw["success_margin"], name="success_margin"),
            label_delay_minutes=(delay[0], delay[1]),
            missing_label_rate=_decimal(raw["missing_label_rate"], name="missing_label_rate"),
            false_confirm_rate=_decimal(raw["false_confirm_rate"], name="false_confirm_rate"),
            false_reject_rate=_decimal(raw["false_reject_rate"], name="false_reject_rate"),
            audit_budget_sweep=tuple(
                _decimal(value, name="audit_budget_sweep")
                for value in raw.get("audit_budget_sweep", ["0.00", "0.05", "0.10", "0.20"])
            ),
            bootstrap_seed=int(raw["bootstrap_seed"]),
            bootstrap_resamples=int(raw["bootstrap_resamples"]),
            censor_open_cases=bool(raw["censor_open_cases"]),
            negative_control=str(raw["negative_control"]),
            detection_holdout=str(raw["detection_holdout"]),
        )
        for rate in (
            protocol.missing_label_rate,
            protocol.false_confirm_rate,
            protocol.false_reject_rate,
        ):
            if rate < ZERO or rate > ONE:
                raise ValueError("protocol rates must be in [0, 1]")
        if protocol.detection_holdout != "sealed":
            raise ValueError("the detection holdout must stay sealed")
        return protocol

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "split": self.split,
            "primary_metric": self.primary_metric,
            "success_margin": f"{self.success_margin:f}",
            "label_delay_minutes": list(self.label_delay_minutes),
            "missing_label_rate": f"{self.missing_label_rate:f}",
            "false_confirm_rate": f"{self.false_confirm_rate:f}",
            "false_reject_rate": f"{self.false_reject_rate:f}",
            "audit_budget_sweep": [f"{value:f}" for value in self.audit_budget_sweep],
            "bootstrap_seed": self.bootstrap_seed,
            "bootstrap_resamples": self.bootstrap_resamples,
            "censor_open_cases": self.censor_open_cases,
            "negative_control": self.negative_control,
            "detection_holdout": self.detection_holdout,
        }

    def protocol_hash(self) -> str:
        return sha256_hex(canonical_json(self.canonical_dict()))


def load_learning_protocol(path: Path | None = None) -> LearningProtocol:
    raw = yaml.safe_load((path or DEFAULT_LEARNING_PROTOCOL).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("learning protocol must be a YAML mapping")
    return LearningProtocol.from_mapping(raw)


@dataclass(frozen=True, slots=True)
class SimulatedLabel:
    case_id: str
    outcome: OutcomeKind
    source: str
    delay_minutes: int
    recorded_at: datetime


class SimOperatorLabelPolicy:
    """Deterministic sim-operator labels with delay, noise and missing rate."""

    def __init__(self, protocol: LearningProtocol) -> None:
        self._protocol = protocol

    def labels(
        self,
        *,
        cases: Sequence[Mapping[str, Any]],
        truth_positive: Mapping[str, bool],
        at: datetime,
    ) -> tuple[SimulatedLabel, ...]:
        generated: list[SimulatedLabel] = []
        for case in sorted(cases, key=lambda row: str(row["case_id"])):
            case_id = str(case["case_id"])
            digest = hashlib.sha256(f"{self._protocol.protocol_hash()}:{case_id}".encode()).digest()
            rng = random.Random(int.from_bytes(digest[:8], "big"))
            if rng.random() < float(self._protocol.missing_label_rate):
                continue
            positive = bool(truth_positive.get(case_id, False))
            if positive and rng.random() < float(self._protocol.false_reject_rate):
                positive = False
            elif not positive and rng.random() < float(self._protocol.false_confirm_rate):
                positive = True
            delay = rng.randint(
                self._protocol.label_delay_minutes[0],
                self._protocol.label_delay_minutes[1],
            )
            detected = case.get("detection_at")
            if isinstance(detected, str):
                detected = datetime.fromisoformat(detected.replace("Z", "+00:00"))
            if not isinstance(detected, datetime):
                detected = at
            generated.append(
                SimulatedLabel(
                    case_id=case_id,
                    outcome=OutcomeKind.CONFIRMED if positive else OutcomeKind.REJECTED,
                    source="sim_operator",
                    delay_minutes=delay,
                    recorded_at=detected + timedelta(minutes=delay),
                )
            )
        return tuple(generated)


@dataclass(frozen=True, slots=True)
class ArmMetrics:
    name: str
    precision: Decimal
    recall: Decimal
    labels: int
    fitness: Decimal
    cost_fitness: Decimal
    brier: Decimal
    promoted: int = 0
    note: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "precision": f"{self.precision:f}",
            "recall": f"{self.recall:f}",
            "labels": self.labels,
            "fitness": f"{self.fitness:f}",
            "cost_fitness": f"{self.cost_fitness:f}",
            "brier": f"{self.brier:f}",
            "promoted": self.promoted,
            "note": self.note,
        }


@dataclass(frozen=True, slots=True)
class LearningEvaluation:
    dataset_id: str
    run_id: str
    split: str
    protocol: LearningProtocol
    learning_policy: LearningPolicy
    labels: tuple[SimulatedLabel, ...]
    arms: tuple[ArmMetrics, ...]
    negative_control: Mapping[str, Any]
    audits: Mapping[str, Any]
    censoring: Mapping[str, Any]
    holdout_opened: bool
    arms_degenerate: bool = False
    result_valid: bool = True
    detection_holdout_read: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset_id": self.dataset_id,
            "run_id": self.run_id,
            "split": self.split,
            "protocol": self.protocol.canonical_dict(),
            "protocol_hash": self.protocol.protocol_hash(),
            "learning_policy_version": self.learning_policy.policy_version,
            "learning_policy_hash": self.learning_policy.config_hash,
            "label_counts": {
                "total": len(self.labels),
                "confirmed": sum(
                    1 for label in self.labels if label.outcome is OutcomeKind.CONFIRMED
                ),
                "rejected": sum(
                    1 for label in self.labels if label.outcome is OutcomeKind.REJECTED
                ),
            },
            "arms": [arm.to_dict() for arm in self.arms],
            "non_degeneracy": {
                "degenerate": self.arms_degenerate,
                "valid": self.result_valid,
                "arm_signatures": {
                    arm.name: {
                        "precision": f"{arm.precision:f}",
                        "recall": f"{arm.recall:f}",
                        "fitness": f"{arm.fitness:f}",
                        "brier": f"{arm.brier:f}",
                        "labels": arm.labels,
                    }
                    for arm in self.arms
                },
            },
            "negative_control": dict(self.negative_control),
            "audits": dict(self.audits),
            "censoring": dict(self.censoring),
            "holdout_opened": self.holdout_opened,
            "detection_holdout_read": self.detection_holdout_read,
        }


def _p(value: float) -> Decimal:
    return Decimal(str(round(value, 6))).quantize(QUANTUM, rounding=ROUND_HALF_EVEN)


def _case_rows(evaluation: DetectionEvaluation) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for case in evaluation.cases:
        rows.append(
            {
                "case_id": str(case.case_id),
                "gtin": case.gtin,
                "location_key": case.location_key,
                "zone_key": case.zone_key,
                "archetype_family": case.archetype_family,
                "detection_at": case.detection_at,
                "unresolved": case.unresolved,
                "superseded": case.superseded,
            }
        )
    return rows


def evaluate_learning(
    evaluation: DetectionEvaluation,
    *,
    protocol: LearningProtocol,
    learning_policy: LearningPolicy,
    audit_policy: AuditPolicy,
    audit_reserve_share: Decimal = Decimal("0.10"),
    controller_minutes: int = 180,
    open_holdout: bool = False,
    signoff_role: str | None = None,
) -> LearningEvaluation:
    """Evaluate labels, fitness and audits on an already-detected dataset.

    The demo path refuses holdout splits unless ``open_holdout`` is set, a protocol hash is
    supplied and the split is the learning holdout. The detection holdout is always refused.
    """
    split = evaluation.dataset.scenario.split
    try:
        assert_evaluable(split)
    except HoldoutSealedError:
        if split != protocol.split or not open_holdout:
            raise
        if not signoff_role:
            raise HoldoutSealedError("learning holdout sign-off role is required") from None
        open_learning_holdout(
            evaluation.dataset.directory,
            protocol_hash=protocol.protocol_hash(),
            signoff_role=signoff_role,
        )
    if split == "detection_holdout":
        raise HoldoutSealedError("the detection holdout is sealed until Phase 7")

    truth_positive = {
        str(case_id) for case_id in evaluation.metrics.all_truth.table.matched_case_ids
    }
    rows = _case_rows(evaluation)
    at = evaluation.dataset.scenario.run_end
    policy = SimOperatorLabelPolicy(protocol)
    # The demo simulation labels detected cases as if they had reached a controller outcome;
    # the configured missing rate is the censoring mechanism. Production censors a case with
    # no recorded outcome at the window end.
    labels = policy.labels(
        cases=rows,
        truth_positive={key: True for key in truth_positive},
        at=at,
    )
    labelled_ids = {row.case_id for row in labels}
    censored = [row for row in rows if row["case_id"] not in labelled_ids and row["unresolved"]]
    # Fitness uses the detection evaluation's case precision as the underlying detector
    # outcome. Labels only shape fitness; they cannot change detection in Phase 6.
    scope = evaluation.metrics.injection_only.metrics
    precision = _p(scope.precision)
    recall = _p(scope.recall)
    true_labels = sum(1 for row in labels if row.case_id in truth_positive)
    false_labels = len(labels) - true_labels
    fitness = count_fitness(
        true_labels,
        false_labels,
        prior_tp=learning_policy.fitness.prior_tp,
        prior_fp=learning_policy.fitness.prior_fp,
    )
    brier = _brier(labels, truth_positive)
    selected_name = str(evaluation.tournament.get("selected_arm", ""))
    selected_arm = next(
        (
            arm
            for arm in evaluation.tournament.get("arms", [])
            if str(arm.get("name")) == selected_name
        ),
        None,
    )
    baseline_precision = _p(float(selected_arm["precision"])) if selected_arm else precision
    baseline_recall = _p(float(selected_arm["recall"])) if selected_arm else recall
    arms = (
        ArmMetrics(
            name="learning_on",
            precision=precision,
            recall=recall,
            labels=len(labels),
            fitness=fitness,
            cost_fitness=fitness,
            brier=brier,
            note="Phase 6 learning does not retrain detectors; precision/recall are unchanged.",
        ),
        ArmMetrics(
            name="frozen",
            precision=precision,
            recall=recall,
            labels=len(labels),
            fitness=fitness,
            cost_fitness=fitness,
            brier=brier,
            note="Frozen mode records no memory, candidates or promotions.",
        ),
        ArmMetrics(
            name="strong_baseline",
            precision=baseline_precision,
            recall=baseline_recall,
            labels=len(labels),
            fitness=fitness,
            cost_fitness=fitness,
            brier=brier,
            note="Phase 4 tournament-selected detector set.",
        ),
    )
    shuffled = _shuffled_control(labels, truth_positive)
    calibrated = {
        (str(result.gtin), str(result.location_key)): result.calibrated_probability
        for result in evaluation.calibrated_results
        if result.calibrated_probability is not None
    }
    audits = _audit_slice(
        rows=rows,
        truth_positive=truth_positive,
        protocol=protocol,
        audit_policy=audit_policy,
        audit_reserve_share=audit_reserve_share,
        controller_minutes=controller_minutes,
        detected_true_positives=scope.true_positives,
        calibrated=calibrated,
        eligible_frame=_eligible_audit_frame(evaluation),
    )
    signatures = {
        arm.name: (arm.precision, arm.recall, arm.fitness, arm.cost_fitness, arm.brier, arm.labels)
        for arm in arms
    }
    degenerate = len(set(signatures.values())) == 1
    return LearningEvaluation(
        dataset_id=evaluation.dataset.dataset_id,
        run_id=evaluation.dataset.run_id,
        split=split,
        protocol=protocol,
        learning_policy=learning_policy,
        labels=labels,
        arms=arms,
        negative_control=shuffled,
        audits=audits,
        censoring={
            "open_cases": sum(1 for row in rows if row["unresolved"]),
            "censored": len(censored),
            "labelled": len(labels),
            "ages_hours": [
                max(0, int((at - row["detection_at"]).total_seconds() // 3600)) for row in censored
            ],
        },
        holdout_opened=split == protocol.split and open_holdout,
        arms_degenerate=degenerate,
        result_valid=not degenerate,
    )


def _brier(labels: Sequence[SimulatedLabel], truth_positive: set[str]) -> Decimal:
    if not labels:
        return ZERO
    total = ZERO
    for row in labels:
        observed = ONE if row.case_id in truth_positive else ZERO
        predicted = ONE if row.outcome is OutcomeKind.CONFIRMED else ZERO
        total += (predicted - observed) ** 2
    return (total / Decimal(len(labels))).quantize(QUANTUM, rounding=ROUND_HALF_EVEN)


def _shuffled_control(labels: Sequence[SimulatedLabel], truth_positive: set[str]) -> dict[str, Any]:
    if not labels:
        return {"method": "shuffled_labels", "fitness": None, "note": "no labels"}
    # A negative control must destroy the signal, not just permute an imbalanced label
    # vector. Draw balanced pseudo-labels independently of truth.
    rng = random.Random(17)
    tp = 0
    fp = 0
    for row in labels:
        pseudo_confirmed = rng.random() < 0.5
        if not pseudo_confirmed:
            continue
        if row.case_id in truth_positive:
            tp += 1
        else:
            fp += 1
    return {
        "method": "shuffled_labels",
        "fitness": f"{count_fitness(tp, fp):f}",
        "tp": tp,
        "fp": fp,
        "note": (
            "Balanced pseudo-labels should not exceed the real signal; with eight labels "
            "the shuffled estimate has wide variance, so the unit test and the larger "
            "evaluation should be read together."
        ),
    }


def _eligible_audit_frame(evaluation: DetectionEvaluation) -> tuple[AuditFrameLocation, ...]:
    """Build the eligible-location frame from the dataset's physical inventory.

    The detected-case frame is retained only as a comparison. Production IPW must sample the
    eligible locations, not the cases that happened to be detected.
    """
    zones = evaluation.dataset.zones
    seen: set[tuple[str, str]] = set()
    frame: list[AuditFrameLocation] = []
    for row in evaluation.dataset.physical_balances:
        key = (row.gtin, row.location_id)
        if key in seen:
            continue
        seen.add(key)
        location = row.location_id
        frame.append(
            AuditFrameLocation(
                gtin=row.gtin,
                location_key=location,
                zone_key=zones.get(location, ""),
                value_bucket="standard",
                zone_risk="cold" if location.upper().startswith("COLD") else "normal",
                confidence_bucket="low",
                archetype_family="unflagged",
            )
        )
    frame.sort(key=lambda item: (item.gtin, item.location_key))
    return tuple(frame)


def _audit_slice(
    *,
    rows: Sequence[Mapping[str, Any]],
    truth_positive: set[str],
    protocol: LearningProtocol,
    audit_policy: AuditPolicy,
    audit_reserve_share: Decimal,
    controller_minutes: int,
    detected_true_positives: int,
    calibrated: Mapping[tuple[str, str], Decimal] | None = None,
    eligible_frame: Sequence[AuditFrameLocation] | None = None,
) -> dict[str, Any]:
    detected_frame: list[AuditFrameLocation] = []
    for row in rows:
        detected_frame.append(
            AuditFrameLocation(
                gtin=str(row["gtin"]),
                location_key=str(row["location_key"]),
                zone_key=str(row["zone_key"]),
                value_bucket="standard",
                zone_risk="normal",
                confidence_bucket="low",
                archetype_family="unflagged",
            )
        )
    source = "eligible_location" if eligible_frame is not None else "detected_case"
    frame = list(eligible_frame) if eligible_frame is not None else detected_frame
    budget = audit_budget_samples(
        controller_minutes=controller_minutes,
        audit_reserve_share=audit_reserve_share,
        minutes_per_count=audit_policy.minutes_per_count,
    )
    planned = plan_audits(
        run_id="eval-learning",
        shift_key="learning",
        frame=frame,
        budget_samples=budget,
        policy=audit_policy,
    )
    observations: list[AuditObservation] = []
    for index, item in enumerate(planned):
        matching = next(
            (
                row
                for row in rows
                if str(row["location_key"]) == item.location.location_key
                and str(row["gtin"]) == item.location.gtin
            ),
            None,
        )
        # Every fourth planned sample is left open to exercise censoring; the rest are
        # labelled by the simulated controller. An unflagged location with no case is a
        # negative audit, not an unlabelled sample.
        if index % 4 == 3:
            indicator: int | None = None
        elif matching is not None and str(matching["case_id"]) in truth_positive:
            indicator = 1
        else:
            indicator = 0
        probability = (calibrated or {}).get((item.location.gtin, item.location.location_key))
        observations.append(
            AuditObservation(
                stratum_key=item.location.stratum().key(),
                selection_probability=item.selection_probability,
                frame_size=item.frame_size,
                indicator=indicator,
                calibrated_probability=probability,
            )
        )
    estimate = ipw_estimate(
        observations=observations,
        detected_true_positives=detected_true_positives,
        policy=audit_policy,
        seed=protocol.bootstrap_seed,
        frame_size=len(frame),
    )
    return {
        "frame_source": source,
        "frame_size": len(frame),
        "detected_frame_size": len(detected_frame),
        "budget_samples": budget,
        "planned": len(planned),
        "sweep": [f"{value:f}" for value in protocol.audit_budget_sweep],
        "ipw": estimate.canonical_dict(),
    }


__all__ = [
    "ArmMetrics",
    "LearningEvaluation",
    "LearningProtocol",
    "SimOperatorLabelPolicy",
    "SimulatedLabel",
    "evaluate_learning",
    "load_learning_protocol",
]
