from __future__ import annotations

from datetime import UTC, datetime

from immune.adapters.in_memory.repositories import InMemoryCaseRepository
from immune.adapters.in_memory.triage import InMemoryTriageRepository
from immune.application.case_lifecycle import CaseLifecycleService
from immune.application.triage_config import load_triage_policy
from immune.domain.cases import CaseStatus


class FixedClock:
    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


def _service() -> tuple[CaseLifecycleService, InMemoryCaseRepository, InMemoryTriageRepository]:
    cases = InMemoryCaseRepository()
    triage = InMemoryTriageRepository()
    service = CaseLifecycleService(
        case_repository=cases,
        triage_repository=triage,
        policy=load_triage_policy(),
        clock=FixedClock(datetime(2026, 1, 5, 9, 0, tzinfo=UTC)),
    )
    return service, cases, triage


def _attach(service: CaseLifecycleService, at: datetime, **overrides):
    values = {
        "run_id": "run-2026-01-05-a",
        "gtin": "01234567890123",
        "location_key": "BIN-A-01",
        "family": "phantom_receipt",
        "provisional": False,
        "at": at,
    }
    values.update(overrides)
    return service.attach_alarm(**values)  # type: ignore[arg-type]


def test_active_episode_stays_one_case() -> None:
    service, cases, _triage = _service()
    first, created = _attach(service, datetime(2026, 1, 5, 9, 0, tzinfo=UTC))
    second, created_again = _attach(service, datetime(2026, 1, 5, 9, 5, tzinfo=UTC))

    assert created is True
    assert created_again is False
    assert first is not None and second is not None
    assert first.case_id == second.case_id
    assert cases.count("run-2026-01-05-a") == 1


def test_cooldown_suppresses_and_reopen_links_parent() -> None:
    service, _cases, triage = _service()
    first, _ = _attach(service, datetime(2026, 1, 5, 9, 0, tzinfo=UTC))
    assert first is not None
    triaged = service.transition(
        first, CaseStatus.TRIAGED, at=datetime(2026, 1, 5, 9, 30, tzinfo=UTC), reason="scored"
    )
    actioned = service.transition(
        triaged,
        CaseStatus.ACTIONED,
        at=datetime(2026, 1, 5, 9, 45, tzinfo=UTC),
        reason="count_task_created",
    )
    closed = service.close(
        actioned,
        CaseStatus.CLOSED_CONFIRMED,
        at=datetime(2026, 1, 5, 10, 0, tzinfo=UTC),
        reason="outcome_confirmed",
    )
    assert closed.cooldown_until is not None

    suppressed, created = _attach(service, datetime(2026, 1, 5, 10, 30, tzinfo=UTC))
    assert suppressed is None
    assert created is False
    assert len(triage.list_suppressions("run-2026-01-05-a")) == 1

    reopened, created_later = _attach(
        service,
        datetime(2026, 1, 6, 12, 0, tzinfo=UTC),
    )
    assert created_later is True
    assert reopened is not None
    assert reopened.case_id != first.case_id
    assert reopened.parent_case_id == first.case_id
    assert reopened.episode_count == 2
    links = triage.list_links(first.case_id)
    assert len(links) == 1
    assert links[0].child_case_id == reopened.case_id


def test_promotion_and_supersession() -> None:
    service, _cases, _triage = _service()
    case, _ = _attach(
        service,
        datetime(2026, 1, 5, 9, 0, tzinfo=UTC),
        provisional=True,
    )
    assert case is not None
    promoted = service.promote_or_supersede(
        case, at=datetime(2026, 1, 5, 9, 30, tzinfo=UTC), contradiction=False
    )
    assert promoted.provisional_basis is False

    provisional, _ = _attach(
        service,
        datetime(2026, 1, 5, 10, 0, tzinfo=UTC),
        location_key="BIN-A-02",
        provisional=True,
    )
    assert provisional is not None
    superseded = service.promote_or_supersede(
        provisional,
        at=datetime(2026, 1, 5, 10, 30, tzinfo=UTC),
        contradiction=True,
    )
    assert superseded.status == "SUPERSEDED"
    assert superseded.cooldown_until is None


def test_expiry_is_not_a_silent_close() -> None:
    service, _cases, _triage = _service()
    case, _ = _attach(service, datetime(2026, 1, 5, 9, 0, tzinfo=UTC))
    assert case is not None
    triaged = service.transition(
        case, CaseStatus.TRIAGED, at=datetime(2026, 1, 5, 9, 5, tzinfo=UTC), reason="scored"
    )
    waiting = service.transition(
        triaged,
        CaseStatus.AWAITING_APPROVAL,
        at=datetime(2026, 1, 5, 9, 10, tzinfo=UTC),
        reason="approval_requested",
    )
    expired = service.expire(
        waiting, at=datetime(2026, 1, 5, 20, 0, tzinfo=UTC), reason="approval_expired"
    )
    assert expired.status == "EXPIRED"
    assert expired.closed_at is not None
    assert expired.close_reason == "expired"
