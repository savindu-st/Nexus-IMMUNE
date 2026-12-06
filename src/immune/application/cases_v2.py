"""Phase 2 case promotion and supersession.

The Phase 1 case service remains the fixed-arrival oracle. This service adds canonical
evidence versions, state basis, feature-window references and the promotion/supersession
transition required by the event-time twin.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from immune.application.canonical import state_hash
from immune.application.ports import CaseRecord, CaseRepository, Clock
from immune.domain.cases import EvidenceCard, EvidenceReason, ShadowAction, case_key
from immune.domain.errors import CaseKeyConflict, EvidenceConflict
from immune.domain.ids import case_id_for, evidence_id_for, shadow_action_id_for
from immune.domain.innate import Alarm
from immune.domain.twin import StockKey
from immune.domain.twin_v2 import (
    FeatureWindow,
    Obligation,
    TwinPolicyV2,
    TwinStateV2,
)


def _latest_windows(state: TwinStateV2, gtin: str, location_id: str) -> tuple[UUID, ...]:
    rows = [
        window
        for window in state.feature_windows.values()
        if gtin in window.entity_key and location_id in window.entity_key
    ]
    rows.sort(key=lambda row: (row.window_end, row.feature_version))
    return tuple(row.feature_window_id for row in rows[-2:])


class Phase2CaseService:
    def __init__(
        self,
        repository: CaseRepository,
        clock: Clock,
        *,
        policy: TwinPolicyV2 | None = None,
    ) -> None:
        self._repository = repository
        self._clock = clock
        self._policy = policy or TwinPolicyV2()

    def handle(self, alarm: Alarm, state: TwinStateV2) -> CaseRecord:
        key = case_key(alarm.run_id, alarm.gtin, alarm.location_key, alarm.archetype_family)
        case = self._repository.get_by_key(alarm.run_id, key)
        if case is None:
            candidate = CaseRecord(
                case_id=case_id_for(key),
                run_id=alarm.run_id,
                case_key=key,
                status="OPEN",
                version=0,
                primary_archetype=alarm.archetype_family.value,
                provisional_basis=True,
                created_at=self._clock.now(),
                first_seen=alarm.opened_at,
                last_seen=alarm.fired_at,
            )
            try:
                case = self._repository.create(candidate)
            except CaseKeyConflict:
                loaded = self._repository.get_by_key(alarm.run_id, key)
                if loaded is None:
                    raise
                case = loaded
        if not self._repository.list_evidence(case.case_id, limit=10_000):
            obligation = state.obligations.get(alarm.obligation_id)
            evidence = self._evidence(
                alarm=alarm,
                state=state,
                case_id=case.case_id,
                version=1,
                obligation=obligation,
                basis="provisional",
                provisional=True,
                finalized_at=None,
            )
            try:
                evidence = self._repository.append_evidence(evidence)
            except EvidenceConflict:
                existing = self._repository.list_evidence(case.case_id, limit=1)
                if not existing:
                    raise
                evidence = existing[0]
            case = self._repository.update(
                replace(
                    case,
                    evidence_version=evidence.version,
                    last_seen=alarm.fired_at,
                ),
                expected_version=case.version,
            )
        self._repository.record_shadow_action(
            ShadowAction(
                shadow_action_id=shadow_action_id_for(case.case_id, "L2_count"),
                run_id=alarm.run_id,
                case_id=case.case_id,
                action="L2_count",
                target_location_id=alarm.location_key,
                reason_code=alarm.reason_code,
                policy_version=self._policy.policy_version,
                created_at=self._clock.now(),
            )
        )
        return case

    def promote(self, case: CaseRecord, state: TwinStateV2, *, at: datetime) -> CaseRecord:
        if not case.provisional_basis and case.canonical_state_revision is not None:
            return case
        obligation = self._case_obligation(case)
        evidence = self._evidence(
            alarm=None,
            state=state,
            case_id=case.case_id,
            version=case.evidence_version + 1,
            obligation=obligation,
            basis="canonical",
            provisional=False,
            finalized_at=at,
        )
        evidence = self._append_idempotent(case, evidence)
        return self._repository.update(
            replace(
                case,
                provisional_basis=False,
                canonical_state_revision=state.state_revision,
                finalized_at=at,
                evidence_version=evidence.version,
                last_seen=at,
            ),
            expected_version=case.version,
        )

    def supersede(
        self,
        case: CaseRecord,
        state: TwinStateV2,
        *,
        correction_id: UUID,
        at: datetime,
    ) -> CaseRecord:
        if case.status == "SUPERSEDED":
            return case
        obligation = self._case_obligation(case)
        evidence = self._evidence(
            alarm=None,
            state=state,
            case_id=case.case_id,
            version=case.evidence_version + 1,
            obligation=obligation,
            basis="canonical",
            provisional=False,
            finalized_at=at,
        )
        evidence = self._append_idempotent(case, evidence)
        return self._repository.update(
            replace(
                case,
                status="SUPERSEDED",
                provisional_basis=False,
                canonical_state_revision=state.state_revision,
                finalized_at=at,
                superseded_by_correction_id=correction_id,
                evidence_version=evidence.version,
                last_seen=at,
            ),
            expected_version=case.version,
        )

    def mark_plan_revision(self, case: CaseRecord) -> CaseRecord:
        return self._repository.update(
            replace(case, plan_revision_required=True), expected_version=case.version
        )

    def mark_reconciliation(self, case: CaseRecord) -> CaseRecord:
        return self._repository.update(
            replace(case, reconciliation_required=True), expected_version=case.version
        )

    def refresh_windows(self, case: CaseRecord, state: TwinStateV2, *, at: datetime) -> CaseRecord:
        rows = self._repository.list_evidence(case.case_id, limit=10_000)
        if not rows:
            return case
        latest = rows[-1]
        if latest.feature_window_ids:
            return case
        obligation = state.obligations.get(latest.obligation_id)
        if obligation is None:
            return case
        evidence = self._evidence(
            alarm=None,
            state=state,
            case_id=case.case_id,
            version=latest.version + 1,
            obligation=obligation,
            basis="canonical",
            provisional=False,
            finalized_at=case.finalized_at or at,
        )
        if not evidence.feature_window_ids:
            return case
        evidence = self._append_idempotent(case, evidence)
        return self._repository.update(
            replace(case, evidence_version=evidence.version),
            expected_version=case.version,
        )

    def list_cases(self, run_id: str) -> tuple[CaseRecord, ...]:
        return tuple(self._repository.list_cases(run_id, limit=100_000))

    def initial_evidence(self, case_id: UUID) -> EvidenceCard | None:
        rows = self._repository.list_evidence(case_id, limit=1)
        return rows[0] if rows else None

    def _append_idempotent(self, case: CaseRecord, evidence: EvidenceCard) -> EvidenceCard:
        existing = self._repository.find_evidence(
            case.case_id, evidence.obligation_id, evidence.reason_code.value
        )
        if existing is not None and existing.version >= evidence.version:
            return existing
        try:
            return self._repository.append_evidence(evidence)
        except EvidenceConflict:
            rows = self._repository.list_evidence(
                case.case_id, after_version=evidence.version - 1, limit=1
            )
            if not rows:
                raise
            return rows[0]

    def _case_obligation(self, case: CaseRecord) -> Obligation | None:
        rows = self._repository.list_evidence(case.case_id, limit=1)
        if not rows:
            return None
        # Evidence carries the obligation id; the state lookup happens in _evidence.
        return None

    def _evidence(
        self,
        *,
        alarm: Alarm | None,
        state: TwinStateV2,
        case_id: UUID,
        version: int,
        obligation: Obligation | None,
        basis: str,
        provisional: bool,
        finalized_at: datetime | None,
    ) -> EvidenceCard:
        if alarm is None:
            rows = self._repository.list_evidence(case_id, limit=1)
            if rows:
                obligation = state.obligations.get(rows[0].obligation_id) or obligation
            if obligation is None:
                raise EvidenceConflict(
                    "cannot append canonical evidence without an obligation",
                    case_id=str(case_id),
                )
            reason = self._reason_for(obligation)
            gtin = obligation.gtin
            location_id = obligation.location_id
            lot_id = obligation.lot_id
            qty = obligation.remaining_qty
            deadline = obligation.deadline
            opened_at = obligation.opened_at
            opened_by = obligation.opened_by_event_id
        else:
            reason = alarm.reason_code
            gtin = alarm.gtin
            location_id = alarm.location_key
            lot_id = obligation.lot_id if obligation is not None else "unknown"
            qty = obligation.remaining_qty if obligation is not None else Decimal("0.000")
            deadline = alarm.deadline
            opened_at = alarm.opened_at
            opened_by = alarm.fired_by_event_id
        key = StockKey(state.run_id, gtin, location_id, lot_id)
        balance = state.balances.get(key)
        aggregate_version = (
            balance.version
            if balance is not None
            else (obligation.version if obligation is not None else 0)
        )
        digest = state_hash(state.canonical_dict())
        event_ids = (opened_by,) if alarm is None else (opened_by, alarm.fired_by_event_id)
        windows = _latest_windows(state, gtin, location_id)
        return EvidenceCard(
            evidence_id=evidence_id_for(case_id, version),
            case_id=case_id,
            run_id=state.run_id,
            version=version,
            reason_code=reason,
            state_revision=state.state_revision,
            aggregate_version=aggregate_version,
            state_hash=digest.hex(),
            event_ids=tuple(dict.fromkeys(event_ids)),
            obligation_id=obligation.obligation_id if obligation is not None else UUID(int=0),
            gtin=gtin,
            location_id=location_id,
            lot_id=lot_id,
            qty=max(Decimal("0.000"), qty),
            deadline=deadline,
            observed_at=finalized_at or opened_at,
            provisional=provisional,
            policy_version=(
                obligation.policy_version if obligation is not None else self._policy.policy_version
            ),
            created_at=self._clock.now(),
            state_basis=basis,
            state_hash_version="twin.v2",
            feature_window_ids=windows,
            canonical_state_revision=state.state_revision,
            finalized_at=finalized_at,
        )

    @staticmethod
    def _reason_for(obligation: Obligation) -> EvidenceReason:
        from immune.domain.twin_v2 import ObligationKind

        if obligation.kind is ObligationKind.QA_HOLD:
            return EvidenceReason.COLD_CHAIN
        if obligation.kind is ObligationKind.COUNT_DECISION:
            return EvidenceReason.WRONG_LOCATION
        return EvidenceReason.PHANTOM_RECEIPT


def latest_feature_windows(state: TwinStateV2) -> tuple[FeatureWindow, ...]:
    rows = sorted(
        state.feature_windows.values(), key=lambda row: (row.window_end, str(row.feature_window_id))
    )
    return tuple(rows[-2:])


def shadow_for_alarm(alarm: Alarm, case_id: UUID) -> ShadowAction:
    return ShadowAction(
        shadow_action_id=shadow_action_id_for(case_id, "L2_count"),
        run_id=alarm.run_id,
        case_id=case_id,
        action="L2_count",
        target_location_id=alarm.location_key,
        reason_code=alarm.reason_code,
        policy_version="policy.phase2.v1",
        created_at=alarm.fired_at,
    )
