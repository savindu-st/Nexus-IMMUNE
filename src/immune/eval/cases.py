"""Case observation extraction for the evaluation matcher (MAT1, MAT5).

Reads the Phase 2 case and evidence repositories directly; it never calls the live API and
never reads truth. Provisional cases keep their finalized status so the matcher can score
them on the outcome that existed at the end of the run.
"""

from __future__ import annotations

from collections.abc import Mapping

from immune.application.ports import CaseRepository
from immune.domain.evaluation import EvaluationCase
from immune.domain.time import ensure_utc


def _case_key_parts(case_key: str, run_id: str) -> tuple[str, str, str]:
    parts = case_key.split("|")
    if len(parts) == 4 and parts[0] == run_id:
        return parts[1], parts[2], parts[3]
    return "", "", ""


def extract_cases(
    repository: CaseRepository,
    run_id: str,
    zones: Mapping[str, str],
) -> tuple[EvaluationCase, ...]:
    rows: list[EvaluationCase] = []
    for case in repository.list_cases(run_id, limit=1_000_000):
        evidence = repository.list_evidence(case.case_id, limit=1)
        key_gtin, key_location, key_family = _case_key_parts(case.case_key, run_id)
        gtin = evidence[0].gtin if evidence else key_gtin
        location = evidence[0].location_id if evidence else key_location
        family = case.primary_archetype or key_family or "unknown"
        detected = case.created_at or case.first_seen
        detected = detected or (evidence[0].observed_at if evidence else None)
        if detected is None:
            continue
        zone = zones.get(location, location if location.startswith("ZONE-") else "")
        rows.append(
            EvaluationCase(
                case_id=case.case_id,
                run_id=run_id,
                gtin=gtin,
                location_key=location,
                zone_key=zone,
                archetype_family=family,
                status=case.status,
                provisional=case.provisional_basis,
                detection_at=ensure_utc(detected),
                first_seen=ensure_utc(case.first_seen) if case.first_seen else None,
                finalized_at=(ensure_utc(case.finalized_at) if case.finalized_at else None),
                lot_id=evidence[0].lot_id if evidence else None,
            )
        )
    rows.sort(key=lambda row: (row.detection_at, str(row.case_id)))
    return tuple(rows)


__all__ = ["extract_cases"]
