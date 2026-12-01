"""Case, evidence and shadow-control use cases for the Phase 1 slice.

One alarm produces at most one case and one initial evidence card. The case key is the
stable episode identity from architecture §7.1, so a replayed or duplicate alarm attaches
nothing new. The shadow control writer records the action that would have been taken; it
never reserves an approval and never calls a WMS.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal
from uuid import UUID

from immune.application.canonical import state_hash
from immune.application.ports import CaseRecord, CaseRepository, Clock
from immune.domain.cases import EvidenceCard, ShadowAction, case_key
from immune.domain.errors import CaseKeyConflict, EvidenceConflict
from immune.domain.ids import case_id_for, evidence_id_for, shadow_action_id_for
from immune.domain.innate import Alarm
from immune.domain.twin import StockKey, TwinPolicy, TwinState


@dataclass(frozen=True, slots=True)
class CaseOutcome:
    case: CaseRecord
    evidence: EvidenceCard
    shadow: ShadowAction
    created: bool


class CaseService:
    def __init__(
        self,
        repository: CaseRepository,
        clock: Clock,
        *,
        policy: TwinPolicy | None = None,
    ) -> None:
        self._repository = repository
        self._clock = clock
        self._policy = policy or TwinPolicy()

    def handle(self, alarm: Alarm, state: TwinState) -> CaseOutcome:
        key = case_key(alarm.run_id, alarm.gtin, alarm.location_key, alarm.archetype_family)
        case = self._repository.get_by_key(alarm.run_id, key)
        created = False
        if case is None:
            candidate = CaseRecord(
                case_id=case_id_for(key),
                run_id=alarm.run_id,
                case_key=key,
                status="OPEN",
                version=0,
                primary_archetype=alarm.archetype_family.value,
                provisional_basis=alarm.provisional,
                created_at=self._clock.now(),
                first_seen=alarm.opened_at,
                last_seen=alarm.fired_at,
            )
            try:
                case = self._repository.create(candidate)
                created = True
            except CaseKeyConflict:
                case = self._repository.get_by_key(alarm.run_id, key)
                if case is None:
                    raise

        first = self._repository.find_evidence(
            case.case_id, alarm.obligation_id, alarm.reason_code.value
        )
        version = case.evidence_version + 1
        evidence = self._build_evidence(alarm, state, case.case_id, version)
        if first is not None:
            # Replay may re-fire an alarm whose case already has its initial evidence. The
            # card is immutable, so attach the existing one rather than minting a version.
            evidence = first
            if case.evidence_version < evidence.version:
                # Recover the crash window between appending evidence and updating the case.
                case = self._repository.update(
                    replace(
                        case,
                        evidence_version=evidence.version,
                        last_seen=alarm.fired_at,
                    ),
                    expected_version=case.version,
                )
        elif not self._repository.has_evidence(case.case_id, version):
            try:
                evidence = self._repository.append_evidence(evidence)
            except EvidenceConflict:
                existing = self._repository.list_evidence(
                    case.case_id, after_version=version - 1, limit=1
                )
                if not existing:
                    raise
                evidence = existing[0]
            case = self._repository.update(
                replace(case, evidence_version=evidence.version, last_seen=alarm.fired_at),
                expected_version=case.version,
            )

        shadow = self._shadow(alarm, case.case_id)
        return CaseOutcome(case=case, evidence=evidence, shadow=shadow, created=created)

    def _build_evidence(
        self, alarm: Alarm, state: TwinState, case_id: UUID, version: int
    ) -> EvidenceCard:
        obligation = state.obligations.get(alarm.obligation_id)
        lot_id = obligation.lot_id if obligation is not None else "unknown"
        balance = state.balances.get(StockKey(alarm.run_id, alarm.gtin, alarm.location_key, lot_id))
        if balance is not None:
            aggregate_version = balance.version
            digest = state_hash(balance.canonical_dict())
            qty = max(balance.on_hand, Decimal("0.000"))
        elif obligation is not None:
            aggregate_version = obligation.version
            digest = state_hash(obligation.canonical_dict())
            qty = obligation.remaining_qty
        else:
            aggregate_version = 0
            digest = state_hash({"run_id": alarm.run_id, "obligation_id": str(alarm.obligation_id)})
            qty = Decimal("0.000")
        event_ids = (
            (alarm.fired_by_event_id,)
            if obligation is None
            else (obligation.opened_by_event_id, alarm.fired_by_event_id)
        )
        return EvidenceCard(
            evidence_id=evidence_id_for(case_id, version),
            case_id=case_id,
            run_id=alarm.run_id,
            version=version,
            reason_code=alarm.reason_code,
            state_revision=state.state_revision,
            aggregate_version=aggregate_version,
            state_hash=digest.hex(),
            event_ids=event_ids,
            obligation_id=alarm.obligation_id,
            gtin=alarm.gtin,
            location_id=alarm.location_key,
            lot_id=lot_id,
            qty=qty,
            deadline=alarm.deadline,
            observed_at=alarm.fired_at,
            provisional=alarm.provisional,
            policy_version=(
                obligation.policy_version if obligation is not None else self._policy.policy_version
            ),
            created_at=self._clock.now(),
        )

    def _shadow(self, alarm: Alarm, case_id: UUID) -> ShadowAction:
        action = ShadowAction(
            shadow_action_id=shadow_action_id_for(case_id, "L2_count"),
            run_id=alarm.run_id,
            case_id=case_id,
            action="L2_count",
            target_location_id=alarm.location_key,
            reason_code=alarm.reason_code,
            policy_version=self._policy.policy_version,
            created_at=self._clock.now(),
        )
        return self._repository.record_shadow_action(action)
