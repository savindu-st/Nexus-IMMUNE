"""Stage 0 innate rules (architecture §6.1) for the Phase 1 slice.

Only one rule exists: an open putaway obligation that passed its deadline while its source
is healthy becomes a provisional ``phantom_receipt`` alarm. Silence is weak evidence, so the
alarm never claims loss and never triggers a control action.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from immune.domain.aggregates import CaseKey
from immune.domain.cases import ArchetypeFamily, EvidenceReason
from immune.domain.ids import alarm_id_for
from immune.domain.twin import PutawayObligation, TwinState


class AlarmReason(StrEnum):
    PHANTOM_RECEIPT = "phantom_receipt"


@dataclass(frozen=True, slots=True)
class Alarm:
    """A provisional innate alarm, before it becomes a case."""

    alarm_id: UUID
    run_id: str
    gtin: str
    location_key: str
    archetype_family: ArchetypeFamily
    reason_code: EvidenceReason
    obligation_id: UUID
    opened_at: datetime
    deadline: datetime
    fired_at: datetime
    fired_by_event_id: UUID
    state_revision: int
    provisional: bool = True

    @property
    def case_key(self) -> str:
        return CaseKey(
            self.run_id,
            self.gtin,
            self.location_key,
            self.archetype_family.value,
        ).as_string()


def overdue_putaway_alarms(
    state: TwinState,
    *,
    at: datetime,
    fired_by_event_id: UUID,
) -> tuple[Alarm, ...]:
    """Return one alarm per overdue obligation whose source is healthy.

    The source-health check is the Phase 1 version of the §4.6 rule: a dead source must not
    be mistaken for missing stock. Ticks advance ``at``; they do not make a source healthy.
    """
    alarms: list[Alarm] = []
    for obligation in state.overdue_open_obligations(at):
        alarm_id = alarm_id_for(
            state.run_id, obligation.obligation_id, AlarmReason.PHANTOM_RECEIPT.value
        )
        if alarm_id in state.raised_alarm_ids:
            continue
        source = state.sources.get(obligation.source_id)
        if source is None or not source.is_healthy(at):
            continue
        alarms.append(
            Alarm(
                alarm_id=alarm_id,
                run_id=state.run_id,
                gtin=obligation.gtin,
                location_key=obligation.location_id,
                archetype_family=ArchetypeFamily.PHANTOM_RECEIPT,
                reason_code=EvidenceReason.PHANTOM_RECEIPT,
                obligation_id=obligation.obligation_id,
                opened_at=obligation.opened_at,
                deadline=obligation.deadline,
                fired_at=at,
                fired_by_event_id=fired_by_event_id,
                state_revision=state.state_revision,
            )
        )
    alarms.sort(key=lambda alarm: (alarm.deadline, str(alarm.alarm_id)))
    return tuple(alarms)


def obligation_for(state: TwinState, alarm: Alarm) -> PutawayObligation | None:
    return state.obligations.get(alarm.obligation_id)
