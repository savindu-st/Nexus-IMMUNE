"""Finalized-only action log scope for Phase 2 (FZ2/CS5)."""

from __future__ import annotations

from uuid import UUID

from immune.application.canonical import action_log_hash
from immune.application.ports import CaseRepository, TriageRepository


def build_finalized_action_log(
    repository: CaseRepository,
    run_id: str,
    *,
    triage_repository: TriageRepository | None = None,
) -> list[dict[str, object]]:
    """Finalized records only: provisional cases/evidence are excluded by default.

    A ``SUPERSEDED`` case is a finalized record and stays in the hash. Evidence is included
    when it carries the canonical basis; the initial provisional card is not. Phase 5 plans,
    approvals, action tasks, control commands and outcomes are included when a triage
    repository is supplied; Phase 1-4 scenarios pass none and keep their golden hashes.
    """
    records: list[dict[str, object]] = []
    cases = list(repository.list_cases(run_id, limit=100_000))
    included: set[UUID] = set()
    for case in cases:
        if case.provisional_basis and case.status != "SUPERSEDED":
            continue
        included.add(case.case_id)
        records.append(dict(case.canonical_dict_v2()))
        for evidence in repository.list_evidence(case.case_id, limit=10_000):
            if evidence.state_basis == "canonical" or not evidence.provisional:
                records.append(evidence.canonical_dict_v2())
        for shadow in repository.list_shadow_actions(case.case_id):
            records.append(dict(shadow.canonical_dict()))
    if triage_repository is not None:
        for plan in triage_repository.list_plans(run_id, limit=100_000):
            records.append(dict(plan.canonical_dict()))
        for approval in triage_repository.list_approvals(run_id, limit=100_000):
            records.append(dict(approval.canonical_dict()))
        for command in triage_repository.list_commands(run_id, limit=100_000):
            records.append(dict(command.canonical_dict()))
        for outcome in triage_repository.list_outcomes(run_id, limit=100_000):
            records.append(dict(outcome.canonical_dict()))
        for case_id in included:
            for task in triage_repository.list_tasks(case_id):
                records.append(dict(task.canonical_dict()))
    return records


def finalized_action_log_digest(
    repository: CaseRepository, run_id: str, *, triage_repository: TriageRepository | None = None
) -> str:
    return action_log_hash(
        build_finalized_action_log(repository, run_id, triage_repository=triage_repository)
    ).hex()


def build_fixed_arrival_action_log(
    repository: CaseRepository, run_id: str
) -> list[dict[str, object]]:
    """The Phase 1 scope, kept explicit for replay tests and comparison."""
    records: list[dict[str, object]] = []
    for case in repository.list_cases(run_id, limit=100_000):
        records.append(dict(case.canonical_dict()))
        for evidence in repository.list_evidence(case.case_id, limit=10_000):
            records.append(evidence.canonical_dict())
        for shadow in repository.list_shadow_actions(case.case_id):
            records.append(dict(shadow.canonical_dict()))
    return records


def case_counts(repository: CaseRepository, run_id: str) -> tuple[int, int]:
    cases = repository.list_cases(run_id, limit=100_000)
    provisional = sum(1 for case in cases if case.provisional_basis)
    superseded = sum(1 for case in cases if case.status == "SUPERSEDED")
    return provisional, superseded


__all__ = [
    "build_finalized_action_log",
    "build_fixed_arrival_action_log",
    "case_counts",
    "finalized_action_log_digest",
]
