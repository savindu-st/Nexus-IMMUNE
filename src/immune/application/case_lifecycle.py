"""Phase 5 case lifecycle and episode identity."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from uuid import UUID

from immune.application.case_identity import CaseIdentityPolicy
from immune.application.ports import CaseRecord, CaseRepository, Clock, TriageRepository
from immune.domain.cases import ArchetypeFamily, CaseStatus, case_key
from immune.domain.ids import case_id_for, case_link_id_for, suppression_id_for
from immune.domain.triage import (
    CaseLink,
    LinkRelation,
    SuppressionRecord,
    TriagePolicy,
    TriageReason,
    assert_case_transition,
    case_cooldown_until,
)


class CaseLifecycleService:
    def __init__(
        self,
        *,
        case_repository: CaseRepository,
        triage_repository: TriageRepository,
        policy: TriagePolicy,
        clock: Clock,
        identity_policy: CaseIdentityPolicy | None = None,
    ) -> None:
        self._cases = case_repository
        self._triage = triage_repository
        self._policy = policy
        self._clock = clock
        self._identity = identity_policy or CaseIdentityPolicy()

    def attach_alarm(
        self,
        *,
        run_id: str,
        gtin: str,
        location_key: str,
        family: str,
        provisional: bool,
        at: datetime,
        alarm_id: UUID | None = None,
    ) -> tuple[CaseRecord | None, bool]:
        """Attach an alarm to the active episode or open a new one.

        Returns ``(case, created)``. ``case`` is ``None`` when a cooldown suppression is
        active; the alarm is recorded as a suppression, not a case.
        """
        family_value = ArchetypeFamily(str(family))
        key = case_key(run_id, gtin, location_key, family_value)
        if self._identity.enabled:
            primary = self._compatible_primary(
                run_id=run_id,
                gtin=gtin,
                location_key=location_key,
                family=family_value,
                at=at,
                current_key=key,
            )
            if primary is not None:
                self._record_duplicate(
                    primary=primary,
                    run_id=run_id,
                    key=key,
                    alarm_id=alarm_id,
                    at=at,
                )
                return (
                    self._cases.update(
                        replace(primary, last_seen=at), expected_version=primary.version
                    ),
                    False,
                )
        current = self._cases.get_by_key(run_id, key)
        if current is not None and current.status in {
            "OPEN",
            "TRIAGED",
            "AWAITING_APPROVAL",
            "ACTIONED",
        }:
            updated = self._cases.update(
                replace(current, last_seen=at), expected_version=current.version
            )
            return updated, False
        if (
            current is not None
            and current.cooldown_until is not None
            and at < current.cooldown_until
        ):
            starts = at
            self._triage.save_suppression(
                SuppressionRecord(
                    suppression_id=suppression_id_for(run_id, key, starts.isoformat()),
                    run_id=run_id,
                    case_key=key,
                    case_id=current.case_id,
                    alarm_id=alarm_id,
                    reason=TriageReason.COOLDOWN,
                    starts_at=starts,
                    expires_at=current.cooldown_until,
                )
            )
            return None, False
        episode = (current.episode_count + 1) if current is not None else 1
        case_id = case_id_for(key, episode)
        candidate = CaseRecord(
            case_id=case_id,
            run_id=run_id,
            case_key=key,
            status="OPEN",
            version=0,
            primary_archetype=family,
            resolved_location_id=(
                location_key if location_key.startswith(("ZONE", "COLD")) else None
            ),
            parent_case_id=current.case_id if current is not None else None,
            provisional_basis=provisional,
            created_at=at,
            first_seen=at,
            last_seen=at,
            episode_count=episode,
        )
        created = self._cases.create(candidate)
        if current is not None:
            self._triage.save_link(
                CaseLink(
                    link_id=case_link_id_for(current.case_id, created.case_id, "reopen"),
                    run_id=run_id,
                    parent_case_id=current.case_id,
                    child_case_id=created.case_id,
                    relation=LinkRelation.REOPEN,
                    created_at=at,
                )
            )
        return created, True

    def _compatible_primary(
        self,
        *,
        run_id: str,
        gtin: str,
        location_key: str,
        family: ArchetypeFamily,
        at: datetime,
        current_key: str,
    ) -> CaseRecord | None:
        window = timedelta(minutes=self._identity.merge_window_minutes)
        candidates: list[CaseRecord] = []
        for case in self._cases.list_open(run_id, limit=100_000):
            parts = case.case_key.split("|")
            if len(parts) != 4 or parts[0] != run_id:
                continue
            case_gtin, case_location, key_family = parts[1], parts[2], parts[3]
            if case_gtin != gtin or case_location != location_key:
                continue
            if case.case_key == current_key:
                continue
            case_family = case.primary_archetype or key_family
            if not self._identity.compatible(case_family, family.value):
                continue
            stamp = case.last_seen or case.created_at
            if stamp is None or abs((at - stamp).total_seconds()) > window.total_seconds():
                continue
            candidates.append(case)
        if not candidates:
            return None
        return min(
            candidates,
            key=lambda case: (
                -(case.severity if case.severity is not None else 0),
                case.created_at or at,
                str(case.case_id),
            ),
        )

    def _record_duplicate(
        self,
        *,
        primary: CaseRecord,
        run_id: str,
        key: str,
        alarm_id: UUID | None,
        at: datetime,
    ) -> None:
        expires = at + timedelta(minutes=self._identity.merge_window_minutes)
        self._triage.save_suppression(
            SuppressionRecord(
                suppression_id=suppression_id_for(run_id, key, at.isoformat()),
                run_id=run_id,
                case_key=key,
                case_id=primary.case_id,
                alarm_id=alarm_id,
                reason=TriageReason.DUPLICATE,
                starts_at=at,
                expires_at=expires,
            )
        )

    def transition(
        self,
        case: CaseRecord,
        target: CaseStatus,
        *,
        at: datetime,
        reason: str,
        patch: dict[str, object] | None = None,
    ) -> CaseRecord:
        assert_case_transition(case.status, target)
        values: dict[str, object] = {"status": target.value, "last_seen": at}
        if patch:
            values.update(patch)
        return self._cases.update(
            replace(case, **values),  # type: ignore[arg-type]
            expected_version=case.version,
        )

    def close(
        self,
        case: CaseRecord,
        target: CaseStatus,
        *,
        at: datetime,
        reason: str,
    ) -> CaseRecord:
        if target not in {CaseStatus.CLOSED_CONFIRMED, CaseStatus.CLOSED_REJECTED}:
            raise ValueError("close target must be a confirmed or rejected closure")
        return self.transition(
            case,
            target,
            at=at,
            reason=reason,
            patch={
                "closed_at": at,
                "close_reason": (
                    "confirmed" if target is CaseStatus.CLOSED_CONFIRMED else "rejected"
                ),
                "cooldown_until": case_cooldown_until(at, target, self._policy),
                "approval_due_at": None,
            },
        )

    def expire(self, case: CaseRecord, *, at: datetime, reason: str) -> CaseRecord:
        return self.transition(
            case,
            CaseStatus.EXPIRED,
            at=at,
            reason=reason,
            patch={
                "closed_at": at,
                "close_reason": "expired",
                "approval_due_at": None,
            },
        )

    def promote_or_supersede(
        self,
        case: CaseRecord,
        *,
        at: datetime,
        contradiction: bool,
        correction_id: UUID | None = None,
    ) -> CaseRecord:
        if not case.provisional_basis:
            return case
        if contradiction:
            return self.transition(
                case,
                CaseStatus.SUPERSEDED,
                at=at,
                reason="provisional_contradicted",
                patch={
                    "provisional_basis": False,
                    "closed_at": at,
                    "close_reason": "superseded",
                    "superseded_by_correction_id": correction_id,
                },
            )
        return self._cases.update(
            replace(
                case,
                provisional_basis=False,
                finalized_at=at,
                canonical_state_revision=case.canonical_state_revision,
            ),
            expected_version=case.version,
        )


__all__ = ["CaseLifecycleService"]
