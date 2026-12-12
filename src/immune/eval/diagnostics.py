"""Unmatched-case, duplicate-case and FN coverage diagnostics (A1, A2, A3, A5).

The module is evaluation-only: it receives truth episodes and case observations after the
engine has finished and never feeds results back to the engine. It classifies every case
into exactly one bucket, reconciles the totals against the published counts, and emits
JSON, Markdown and a Parquet case table.

The primary denominator is unchanged. ``precision_if_unresolved_tp`` is an upper bound,
not a claim; closing an unmatched case still produces a false positive, never a true
positive.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any
from uuid import UUID

from immune.application.canonical import canonical_json, sha256_hex
from immune.domain.evaluation import Episode, EvaluationCase, TolerancePolicy
from immune.domain.time import ensure_utc, format_utc
from immune.eval.matcher import (
    case_episode_compatible,
    family_compatible,
    location_compatible,
    match_cases,
)
from immune.eval.metrics import ScopeMetrics
from immune.eval.parquet import Column, write_parquet

DIAGNOSTICS_JSON = "diagnostics.json"
DIAGNOSTICS_MARKDOWN = "report.md"
DIAGNOSTICS_CASES = "cases.parquet"
DIAGNOSTICS_MANIFEST = "manifest.json"


class UnmatchedBucket(StrEnum):
    MATCHED = "matched"
    DUPLICATE_ON_MATCHED_EPISODE = "duplicate_on_matched_episode"
    NO_EPISODE = "no_episode"
    FAMILY_MISMATCH = "family_mismatch"
    LOCATION_MISMATCH = "location_mismatch"
    TIME_MISMATCH = "time_mismatch"
    SUPERSEDED_CANDIDATE = "superseded_candidate"
    DATA_GAP = "data_gap"
    UNKNOWN = "unknown"


BUCKETS: tuple[str, ...] = tuple(bucket.value for bucket in UnmatchedBucket)


@dataclass(frozen=True, slots=True)
class CaseDiagnostic:
    case_id: UUID
    case_key: str
    status: str
    family: str
    gtin: str
    location_key: str
    zone_key: str
    lot_id: str | None
    detection_at: datetime
    first_seen: datetime | None
    finalized_at: datetime | None
    close_reason: str | None
    provisional: bool
    unresolved: bool
    matched: bool
    matched_episode_id: str | None
    bucket: str
    duplicate: bool
    nearest_episode_id: str | None
    nearest_episode_archetype: str | None
    nearest_episode_started_at: datetime | None
    gtin_match: bool
    family_match: bool
    location_match: bool
    time_match: bool
    failure_reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": str(self.case_id),
            "case_key": self.case_key,
            "status": self.status,
            "family": self.family,
            "gtin": self.gtin,
            "location_key": self.location_key,
            "zone_key": self.zone_key,
            "lot_id": self.lot_id,
            "detection_at": format_utc(ensure_utc(self.detection_at)),
            "first_seen": format_utc(ensure_utc(self.first_seen)) if self.first_seen else None,
            "finalized_at": (
                format_utc(ensure_utc(self.finalized_at)) if self.finalized_at else None
            ),
            "close_reason": self.close_reason,
            "provisional": self.provisional,
            "unresolved": self.unresolved,
            "matched": self.matched,
            "matched_episode_id": self.matched_episode_id,
            "bucket": self.bucket,
            "duplicate": self.duplicate,
            "nearest_episode_id": self.nearest_episode_id,
            "nearest_episode_archetype": self.nearest_episode_archetype,
            "nearest_episode_started_at": (
                format_utc(ensure_utc(self.nearest_episode_started_at))
                if self.nearest_episode_started_at
                else None
            ),
            "compatibility": {
                "gtin": self.gtin_match,
                "family": self.family_match,
                "location": self.location_match,
                "time": self.time_match,
            },
            "failure_reason": self.failure_reason,
        }


_CASE_COLUMNS: tuple[Column, ...] = (
    ("case_id", "VARCHAR"),
    ("case_key", "VARCHAR"),
    ("status", "VARCHAR"),
    ("family", "VARCHAR"),
    ("gtin", "VARCHAR"),
    ("location_key", "VARCHAR"),
    ("zone_key", "VARCHAR"),
    ("lot_id", "VARCHAR"),
    ("detection_at", "VARCHAR"),
    ("first_seen", "VARCHAR"),
    ("finalized_at", "VARCHAR"),
    ("provisional", "BOOLEAN"),
    ("unresolved", "BOOLEAN"),
    ("matched", "BOOLEAN"),
    ("matched_episode_id", "VARCHAR"),
    ("bucket", "VARCHAR"),
    ("duplicate", "BOOLEAN"),
    ("nearest_episode_id", "VARCHAR"),
    ("nearest_episode_archetype", "VARCHAR"),
    ("nearest_episode_started_at", "VARCHAR"),
    ("gtin_match", "BOOLEAN"),
    ("family_match", "BOOLEAN"),
    ("location_match", "BOOLEAN"),
    ("time_match", "BOOLEAN"),
    ("failure_reason", "VARCHAR"),
)


def case_key(case: EvaluationCase) -> str:
    return f"{case.run_id}|{case.gtin}|{case.location_key}|{case.archetype_family}"


def _nearest_episode(
    case: EvaluationCase,
    episodes: Sequence[Episode],
) -> Episode | None:
    candidates = [episode for episode in episodes if episode.gtin == case.gtin]
    if not candidates:
        return None
    return min(
        candidates,
        key=lambda episode: (
            abs((ensure_utc(episode.started_at) - ensure_utc(case.detection_at)).total_seconds()),
            ensure_utc(episode.started_at),
            str(episode.episode_id),
        ),
    )


def classify_cases(
    *,
    cases: Sequence[EvaluationCase],
    episodes: Sequence[Episode],
    tolerances: TolerancePolicy,
    zones: Mapping[str, str],
) -> tuple[CaseDiagnostic, ...]:
    table = match_cases(tuple(cases), tuple(episodes), tolerances, zones)
    matched_case_to_episode = {match.case_id: match.episode_id for match in table.matches}
    matched_episodes = table.matched_episode_ids
    rows: list[CaseDiagnostic] = []
    for case in sorted(cases, key=lambda row: (ensure_utc(row.detection_at), str(row.case_id))):
        matched_episode = matched_case_to_episode.get(case.case_id)
        same_gtin = [episode for episode in episodes if episode.gtin == case.gtin]
        family_episodes = [
            episode for episode in same_gtin if family_compatible(case.archetype_family, episode)
        ]
        location_episodes = [
            episode
            for episode in family_episodes
            if location_compatible(
                case.location_key,
                episode.location_key,
                zones,
                mode=tolerances.location_mode,
            )
        ]
        compatible_episodes = [
            episode
            for episode in location_episodes
            if case_episode_compatible(case, episode, tolerances, zones)
        ]
        duplicate_episodes = [
            episode for episode in compatible_episodes if episode.episode_id in matched_episodes
        ]
        nearest = _nearest_episode(case, episodes)
        if matched_episode is not None:
            bucket = UnmatchedBucket.MATCHED
        elif case.superseded:
            bucket = UnmatchedBucket.SUPERSEDED_CANDIDATE
        elif case.archetype_family == "data_gap":
            bucket = UnmatchedBucket.DATA_GAP
        elif not same_gtin:
            bucket = UnmatchedBucket.NO_EPISODE
        elif not family_episodes:
            bucket = UnmatchedBucket.FAMILY_MISMATCH
        elif not location_episodes:
            bucket = UnmatchedBucket.LOCATION_MISMATCH
        elif duplicate_episodes:
            bucket = UnmatchedBucket.DUPLICATE_ON_MATCHED_EPISODE
        elif not compatible_episodes:
            bucket = UnmatchedBucket.TIME_MISMATCH
        else:
            bucket = UnmatchedBucket.UNKNOWN
        if bucket is UnmatchedBucket.MATCHED:
            nearest = next(
                (episode for episode in episodes if episode.episode_id == matched_episode),
                nearest,
            )
        elif duplicate_episodes:
            nearest = duplicate_episodes[0]
        flags = {
            "gtin": bool(same_gtin),
            "family": bool(family_episodes),
            "location": bool(location_episodes),
            "time": bool(compatible_episodes),
        }
        if bucket is UnmatchedBucket.MATCHED:
            reason = "matched_to_episode"
        else:
            reason = ";".join(f"{name}={'yes' if value else 'no'}" for name, value in flags.items())
        rows.append(
            CaseDiagnostic(
                case_id=case.case_id,
                case_key=case_key(case),
                status=case.status,
                family=case.archetype_family,
                gtin=case.gtin,
                location_key=case.location_key,
                zone_key=case.zone_key,
                lot_id=case.lot_id,
                detection_at=ensure_utc(case.detection_at),
                first_seen=ensure_utc(case.first_seen) if case.first_seen else None,
                finalized_at=ensure_utc(case.finalized_at) if case.finalized_at else None,
                close_reason=case.close_reason,
                provisional=case.provisional,
                unresolved=case.unresolved,
                matched=bucket is UnmatchedBucket.MATCHED,
                matched_episode_id=str(matched_episode) if matched_episode else None,
                bucket=bucket.value,
                duplicate=bucket is UnmatchedBucket.DUPLICATE_ON_MATCHED_EPISODE,
                nearest_episode_id=str(nearest.episode_id) if nearest else None,
                nearest_episode_archetype=nearest.archetype.value if nearest else None,
                nearest_episode_started_at=ensure_utc(nearest.started_at) if nearest else None,
                gtin_match=flags["gtin"],
                family_match=flags["family"],
                location_match=flags["location"],
                time_match=flags["time"],
                failure_reason=reason,
            )
        )
    return tuple(rows)


def reconcile(
    *,
    diagnostics: Sequence[CaseDiagnostic],
    metrics: ScopeMetrics,
) -> dict[str, Any]:
    counts = Counter(row.bucket for row in diagnostics)
    matched = counts[UnmatchedBucket.MATCHED.value]
    classified_unmatched = sum(
        count
        for bucket, count in counts.items()
        if bucket
        in {
            UnmatchedBucket.DUPLICATE_ON_MATCHED_EPISODE.value,
            UnmatchedBucket.NO_EPISODE.value,
            UnmatchedBucket.FAMILY_MISMATCH.value,
            UnmatchedBucket.LOCATION_MISMATCH.value,
            UnmatchedBucket.TIME_MISMATCH.value,
            UnmatchedBucket.SUPERSEDED_CANDIDATE.value,
            UnmatchedBucket.DATA_GAP.value,
            UnmatchedBucket.UNKNOWN.value,
        }
    )
    total = len(diagnostics)
    unresolved = sum(
        1
        for row in diagnostics
        if row.unresolved
        and not row.matched
        and row.bucket
        not in {
            UnmatchedBucket.SUPERSEDED_CANDIDATE.value,
            UnmatchedBucket.DATA_GAP.value,
        }
    )
    unresolved_classified = sum(
        1
        for row in diagnostics
        if row.unresolved
        and not row.matched
        and row.bucket
        in {
            UnmatchedBucket.DUPLICATE_ON_MATCHED_EPISODE.value,
            UnmatchedBucket.NO_EPISODE.value,
            UnmatchedBucket.FAMILY_MISMATCH.value,
            UnmatchedBucket.LOCATION_MISMATCH.value,
            UnmatchedBucket.TIME_MISMATCH.value,
            UnmatchedBucket.UNKNOWN.value,
        }
    )
    reconciled_total = matched + classified_unmatched
    result = {
        "total_cases": total,
        "matched_cases": matched,
        "classified_unmatched_cases": classified_unmatched,
        "unresolved_cases": unresolved,
        "unresolved_classified": unresolved_classified,
        "metric_true_positives": metrics.true_positives,
        "metric_false_positives": metrics.false_positives,
        "metric_unresolved_cases": metrics.unresolved_cases,
        "reconciled_total": reconciled_total,
        "counts_match": total == reconciled_total,
        "metric_counts_match": (
            matched == metrics.true_positives and unresolved == metrics.unresolved_cases
        ),
    }
    return result


def duplicate_measurement(
    *,
    diagnostics: Sequence[CaseDiagnostic],
    episodes: Sequence[Episode],
    metrics: ScopeMetrics,
    run_end: datetime | None = None,
) -> dict[str, Any]:
    duplicates = [row for row in diagnostics if row.duplicate]
    matched_episode_ids = {
        row.matched_episode_id for row in diagnostics if row.matched and row.matched_episode_id
    }
    counts: Counter[str] = Counter()
    for episode in episodes:
        if str(episode.episode_id) in matched_episode_ids:
            counts[str(episode.episode_id)] = 1
    for row in duplicates:
        if row.nearest_episode_id:
            counts[row.nearest_episode_id] += 1
    distribution = Counter(
        "0" if count == 0 else "1" if count == 1 else "2+" for count in counts.values()
    )
    for episode in episodes:
        if str(episode.episode_id) not in counts:
            distribution["0"] += 1
    duplicate_pairs = Counter(
        (row.family, row.nearest_episode_archetype or "unknown") for row in duplicates
    )
    duplicate_keys = Counter(row.case_key for row in duplicates)
    case_key_counts = Counter(row.case_key for row in diagnostics)
    case_key_collisions = [
        {"case_key": key, "count": count}
        for key, count in sorted(case_key_counts.items(), key=lambda item: (-item[1], item[0]))
        if count > 1
    ]
    resolved_end = run_end
    if resolved_end is None:
        if episodes:
            resolved_end = max(ensure_utc(episode.ended_at) for episode in episodes)
        elif diagnostics:
            resolved_end = max(row.detection_at for row in diagnostics)
    age_buckets: Counter[str] = Counter()
    if resolved_end is not None:
        for row in diagnostics:
            hours = max(0.0, (resolved_end - row.detection_at).total_seconds() / 3600.0)
            if hours <= 1:
                age_buckets["0-1h"] += 1
            elif hours <= 6:
                age_buckets["1-6h"] += 1
            elif hours <= 24:
                age_buckets["6-24h"] += 1
            elif hours <= 24 * 7:
                age_buckets["1-7d"] += 1
            else:
                age_buckets[">7d"] += 1
    duplicate_unresolved = sum(1 for row in duplicates if row.unresolved)
    duplicate_resolved = len(duplicates) - duplicate_unresolved
    denominator_before = metrics.true_positives + metrics.false_positives + metrics.unresolved_cases
    denominator_after = (
        metrics.true_positives
        + (metrics.false_positives - duplicate_resolved)
        + (metrics.unresolved_cases - duplicate_unresolved)
    )
    return {
        "duplicate_cases": len(duplicates),
        "duplicate_rate": round(len(duplicates) / denominator_before, 6)
        if denominator_before
        else 0.0,
        "matched_episodes": len(matched_episode_ids),
        "extra_cases_per_matched_episode": round(len(duplicates) / len(matched_episode_ids), 6)
        if matched_episode_ids
        else 0.0,
        "episodes_with_cases": {
            "0": distribution["0"],
            "1": distribution["1"],
            "2+": distribution["2+"],
        },
        "duplicate_pairs": [
            {"case_family": family, "episode_archetype": archetype, "count": count}
            for (family, archetype), count in sorted(duplicate_pairs.items())
        ],
        "top_duplicate_keys": [
            {"case_key": key, "count": count}
            for key, count in sorted(duplicate_keys.items(), key=lambda item: (-item[1], item[0]))[
                :20
            ]
        ],
        "case_key_collisions": case_key_collisions[:20],
        "case_age_hours_at_run_end": dict(sorted(age_buckets.items())),
        "precision_ceiling": {
            "denominator_before": denominator_before,
            "denominator_after": denominator_after,
            "precision_before": round(metrics.precision, 6),
            "precision_after": round(
                metrics.true_positives / denominator_after if denominator_after else 0.0, 6
            ),
            "unresolved_rate_before": round(metrics.unresolved_rate, 6),
            "unresolved_rate_after": round(
                (metrics.unresolved_cases - duplicate_unresolved) / denominator_after
                if denominator_after
                else 0.0,
                6,
            ),
            "note": "perfect duplicate removal only; the metric itself is unchanged",
        },
    }


def _event_gtin(event: object) -> str | None:
    value = getattr(event, "gtin", None)
    return value if isinstance(value, str) else None


def fn_coverage(
    *,
    cases: Sequence[EvaluationCase],
    episodes: Sequence[Episode],
    diagnostics: Sequence[CaseDiagnostic],
    tolerances: TolerancePolicy,
    zones: Mapping[str, str],
    results: Sequence[Any] | None = None,
    labels: Mapping[int, int] | None = None,
    disabled_families: Sequence[str] = (),
    events: Sequence[Any] | None = None,
) -> dict[str, Any]:
    table = match_cases(tuple(cases), tuple(episodes), tolerances, zones)
    matched_episode_ids = table.matched_episode_ids
    all_case_keys = {case_key(case) for case in cases}
    rows: list[dict[str, Any]] = []
    causes: Counter[str] = Counter()
    for episode in sorted(
        (episode for episode in episodes if episode.episode_id not in matched_episode_ids),
        key=lambda row: (ensure_utc(row.started_at), str(row.episode_id)),
    ):
        same_gtin_cases = [case for case in cases if case.gtin == episode.gtin]
        family_cases = [
            case for case in same_gtin_cases if family_compatible(case.archetype_family, episode)
        ]
        compatible_cases = [
            case
            for case in family_cases
            if case_episode_compatible(case, episode, tolerances, zones)
        ]
        nearby: list[Any] = []
        if results is not None:
            for index, result in enumerate(results):
                if result.gtin != episode.gtin:
                    continue
                if not family_compatible(result.archetype_family, episode):
                    continue
                if not location_compatible(
                    result.location_key,
                    episode.location_key,
                    zones,
                    mode=tolerances.location_mode,
                ):
                    continue
                if not (
                    ensure_utc(episode.started_at) - tolerances.pre_grace
                    <= ensure_utc(result.evidence_window_end)
                    <= ensure_utc(episode.ended_at) + tolerances.post_grace
                ):
                    continue
                nearby.append((index, result))
        observable = 0
        if events is not None:
            started = ensure_utc(episode.started_at)
            ended = ensure_utc(episode.ended_at) + tolerances.post_grace
            observable = sum(
                1
                for event in events
                if _event_gtin(event) == episode.gtin
                and started <= ensure_utc(event.occurred_at) <= ended
            )
        nearby_families = {result.family.value for _index, result in nearby}
        disabled = bool(disabled_families) and nearby_families <= set(disabled_families)
        if disabled:
            cause = "family_disabled"
        elif not nearby and observable == 0:
            cause = "detector_miss_no_observable_events"
        elif not nearby:
            cause = "detector_miss"
        elif not compatible_cases:
            cause = "case_missing"
        else:
            cause = "matcher_not_assigned"
        causes[cause] += 1
        rows.append(
            {
                "episode_id": str(episode.episode_id),
                "archetype": episode.archetype.value,
                "gtin": episode.gtin,
                "location_key": episode.location_key,
                "started_at": format_utc(ensure_utc(episode.started_at)),
                "observable_events": observable,
                "nearby_alarms": len(nearby),
                "nearby_alarm_labels": (
                    [labels[index] for index, _result in nearby if labels and index in labels]
                    if labels is not None
                    else []
                ),
                "nearby_detector_families": sorted(nearby_families),
                "case_created": bool(all_case_keys & {case_key(case) for case in family_cases}),
                "matcher_compatible": bool(compatible_cases),
                "cause": cause,
            }
        )
    return {
        "false_negatives": len(rows),
        "causes": dict(sorted(causes.items())),
        "episodes": rows,
    }


def family_contribution(
    *,
    cases: Sequence[EvaluationCase],
    episodes: Sequence[Episode],
    diagnostics: Sequence[CaseDiagnostic],
    results: Sequence[Any] | None = None,
    labels: Mapping[int, int] | None = None,
) -> dict[str, Any]:
    case_rows: dict[str, Counter[str]] = defaultdict(Counter)
    for row in diagnostics:
        case_rows[row.family]["cases"] += 1
        if row.matched:
            case_rows[row.family]["matched"] += 1
        elif row.bucket in {
            UnmatchedBucket.SUPERSEDED_CANDIDATE.value,
            UnmatchedBucket.DATA_GAP.value,
        }:
            case_rows[row.family]["excluded"] += 1
        elif row.unresolved:
            case_rows[row.family]["unresolved"] += 1
        else:
            case_rows[row.family]["false_positives"] += 1
        if row.duplicate:
            case_rows[row.family]["duplicates"] += 1
    case_table: list[dict[str, Any]] = []
    unearned: list[str] = []
    for family, counts in sorted(case_rows.items()):
        denominator = counts["matched"] + counts["false_positives"] + counts["unresolved"]
        precision = counts["matched"] / denominator if denominator else 0.0
        family_row = {
            "family": family,
            "cases": counts["cases"],
            "matched": counts["matched"],
            "false_positives": counts["false_positives"],
            "unresolved": counts["unresolved"],
            "excluded": counts["excluded"],
            "duplicates": counts["duplicates"],
            "precision": round(precision, 6),
        }
        case_table.append(family_row)
        if counts["matched"] == 0 and counts["cases"] > 0:
            unearned.append(family)
    episode_rows: dict[str, Counter[str]] = defaultdict(Counter)
    matched_episode_ids = {row.matched_episode_id for row in diagnostics if row.matched}
    for episode in episodes:
        episode_rows[episode.archetype.value]["episodes"] += 1
        if str(episode.episode_id) in matched_episode_ids:
            episode_rows[episode.archetype.value]["matched"] += 1
    episode_table = [
        {
            "archetype": archetype,
            "episodes": counts["episodes"],
            "matched": counts["matched"],
            "recall": round(counts["matched"] / counts["episodes"], 6)
            if counts["episodes"]
            else 0.0,
        }
        for archetype, counts in sorted(episode_rows.items())
    ]
    detector_table: list[dict[str, Any]] = []
    if results is not None and labels is not None:
        detector_rows: dict[str, Counter[str]] = defaultdict(Counter)
        detector_cases: dict[str, set[str]] = defaultdict(set)
        for index, result in enumerate(results):
            family = result.family.value
            detector_rows[family]["alarms"] += 1
            label = labels.get(index)
            if label == 1:
                detector_rows[family]["positives"] += 1
            elif label == 0:
                detector_rows[family]["negatives"] += 1
            detector_cases[family].add(
                f"{result.gtin}|{result.location_key}|{result.archetype_family}"
            )
        for family, counts in sorted(detector_rows.items()):
            detector_table.append(
                {
                    "detector_family": family,
                    "alarms": counts["alarms"],
                    "positives": counts["positives"],
                    "negatives": counts["negatives"],
                    "case_keys": len(detector_cases[family]),
                    "precision": round(
                        counts["positives"] / max(1, counts["positives"] + counts["negatives"]),
                        6,
                    ),
                }
            )
            if counts["positives"] == 0 and counts["alarms"] > 0:
                unearned.append(f"detector:{family}")
    return {
        "cases": case_table,
        "episodes": episode_table,
        "detectors": detector_table,
        "unearned_families": sorted(set(unearned)),
    }


def disposition_audit(cases: Sequence[EvaluationCase]) -> dict[str, Any]:
    """Check that only real outcomes carry a disposition; never auto-close a case."""
    rows: list[dict[str, Any]] = []
    anomalies: list[dict[str, Any]] = []
    for case in cases:
        closed_status = case.status in {
            "CLOSED_CONFIRMED",
            "CLOSED_REJECTED",
            "SUPERSEDED",
            "EXPIRED",
        }
        disposition = (
            "confirmed"
            if case.status == "CLOSED_CONFIRMED"
            else "rejected"
            if case.status == "CLOSED_REJECTED"
            else "superseded"
            if case.status == "SUPERSEDED"
            else "expired"
            if case.status == "EXPIRED"
            else "open"
        )
        rows.append(
            {
                "case_id": str(case.case_id),
                "status": case.status,
                "disposition": disposition,
                "finalized_at": (
                    format_utc(ensure_utc(case.finalized_at)) if case.finalized_at else None
                ),
                "close_reason": case.close_reason,
                "closed": closed_status,
                "unresolved": case.unresolved,
            }
        )
        if case.unresolved and case.finalized_at is not None and case.provisional:
            # A promoted provisional case may be finalized while still open; that is not
            # a disposition and must not be counted as one. Record it for review only.
            anomalies.append(
                {
                    "case_id": str(case.case_id),
                    "reason": "open_provisional_case_with_finalized_at",
                }
            )
        if closed_status and not case.close_reason:
            anomalies.append(
                {
                    "case_id": str(case.case_id),
                    "reason": "closed_case_without_reason",
                }
            )
        if case.unresolved and case.close_reason is not None:
            anomalies.append(
                {
                    "case_id": str(case.case_id),
                    "reason": "open_case_with_close_reason",
                }
            )
    return {
        "cases": rows,
        "open_cases": sum(1 for case in cases if case.unresolved),
        "closed_cases": sum(1 for case in cases if not case.unresolved),
        "anomalies": anomalies,
        "auto_closed": 0,
        "note": "unresolved cases stay open and remain in the primary denominator",
    }


def diagnose(
    *,
    cases: Sequence[EvaluationCase],
    episodes: Sequence[Episode],
    metrics: ScopeMetrics,
    tolerances: TolerancePolicy,
    zones: Mapping[str, str],
    results: Sequence[Any] | None = None,
    labels: Mapping[int, int] | None = None,
    disabled_families: Sequence[str] = (),
    events: Sequence[Any] | None = None,
    run_end: datetime | None = None,
) -> dict[str, Any]:
    diagnostics = classify_cases(
        cases=cases,
        episodes=episodes,
        tolerances=tolerances,
        zones=zones,
    )
    buckets = Counter(row.bucket for row in diagnostics)
    return {
        "schema": "immune.diagnostics.v1",
        "buckets": {bucket: buckets[bucket] for bucket in BUCKETS},
        "reconciliation": reconcile(diagnostics=diagnostics, metrics=metrics),
        "duplicates": duplicate_measurement(
            diagnostics=diagnostics,
            episodes=episodes,
            metrics=metrics,
            run_end=run_end,
        ),
        "precision_bounds": {
            "precision": round(metrics.precision, 6),
            "precision_if_unresolved_fp": round(metrics.precision_if_unresolved_fp, 6),
            "precision_if_unresolved_tp": round(metrics.precision_if_unresolved_tp, 6),
            "unresolved_rate": round(metrics.unresolved_rate, 6),
            "note": "the upper bound assumes every unresolved case is a TP; it is not a claim",
        },
        "fn_coverage": fn_coverage(
            cases=cases,
            episodes=episodes,
            diagnostics=diagnostics,
            tolerances=tolerances,
            zones=zones,
            results=results,
            labels=labels,
            disabled_families=disabled_families,
            events=events,
        ),
        "family_contribution": family_contribution(
            cases=cases,
            episodes=episodes,
            diagnostics=diagnostics,
            results=results,
            labels=labels,
        ),
        "dispositions": disposition_audit(cases),
        "cases": [row.to_dict() for row in diagnostics],
    }


def _markdown(report: Mapping[str, Any]) -> str:
    reconciliation = report["reconciliation"]
    bounds = report["precision_bounds"]
    duplicates = report["duplicates"]
    lines = [
        "# IMMUNE improvement diagnostics",
        "",
        "## Case reconciliation",
        "",
        f"- Total cases: {reconciliation['total_cases']}",
        f"- Matched cases: {reconciliation['matched_cases']}",
        f"- Classified unmatched: {reconciliation['classified_unmatched_cases']}",
        f"- Unresolved cases: {reconciliation['unresolved_cases']}",
        f"- Counts match: {str(reconciliation['counts_match']).lower()}",
        f"- Metric counts match: {str(reconciliation['metric_counts_match']).lower()}",
        "",
        "| Bucket | Count |",
        "|---|---:|",
    ]
    for bucket, count in report["buckets"].items():
        lines.append(f"| {bucket} | {count} |")
    lines.extend(
        [
            "",
            "## Precision sensitivity",
            "",
            "| Metric | Value |",
            "|---|---:|",
            f"| Precision (unresolved in denominator) | {bounds['precision']:.6f} |",
            f"| If every unresolved case were FP | {bounds['precision_if_unresolved_fp']:.6f} |",
            f"| If every unresolved case were TP (upper bound) "
            f"| {bounds['precision_if_unresolved_tp']:.6f} |",
            f"| Unresolved rate | {bounds['unresolved_rate']:.6f} |",
            "",
            "## Duplicate cases",
            "",
            f"- Duplicate cases: {duplicates['duplicate_cases']} "
            f"({duplicates['duplicate_rate']:.6f} of eligible)",
            f"- Extra cases per matched episode: {duplicates['extra_cases_per_matched_episode']}",
            f"- Episodes with 0/1/2+ cases: {duplicates['episodes_with_cases']}",
            f"- Case-key collisions: {duplicates['case_key_collisions']}",
            f"- Case age at run end (hours): {duplicates['case_age_hours_at_run_end']}",
            f"- Precision ceiling with perfect duplicate removal: "
            f"{duplicates['precision_ceiling']['precision_after']:.6f}",
            "",
        ]
    )
    if duplicates["duplicate_pairs"]:
        lines.extend(
            [
                "| Case family | Episode archetype | Count |",
                "|---|---|---:|",
            ]
        )
        for row in duplicates["duplicate_pairs"]:
            lines.append(f"| {row['case_family']} | {row['episode_archetype']} | {row['count']} |")
        lines.append("")
    lines.extend(
        [
            "## False-negative coverage",
            "",
            f"- Unmatched injection episodes: {report['fn_coverage']['false_negatives']}",
            f"- Causes: {report['fn_coverage']['causes']}",
            "",
            "## Family contribution",
            "",
            "| Family | Cases | Matched | FP | Unresolved | Duplicates | Precision |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in report["family_contribution"]["cases"]:
        lines.append(
            f"| {row['family']} | {row['cases']} | {row['matched']} | "
            f"{row['false_positives']} | {row['unresolved']} | {row['duplicates']} | "
            f"{row['precision']:.6f} |"
        )
    lines.extend(
        [
            "",
            f"- Unearned families: "
            f"{', '.join(report['family_contribution']['unearned_families']) or 'none'}",
            "",
            "## Dispositions",
            "",
            f"- Open cases: {report['dispositions']['open_cases']}",
            f"- Closed cases: {report['dispositions']['closed_cases']}",
            f"- Auto-closed: {report['dispositions']['auto_closed']}",
            f"- Review anomalies: {len(report['dispositions']['anomalies'])}",
            "",
            "The machine-readable contract is [`diagnostics.json`](diagnostics.json); the "
            "per-case table is [`cases.parquet`](cases.parquet). Generated files are never "
            "hand-edited. Unresolved cases remain in the primary denominator.",
            "",
        ]
    )
    return "\n".join(lines)


def write_diagnostics(report: Mapping[str, Any], *, out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = canonical_json(report)
    (out_dir / DIAGNOSTICS_JSON).write_bytes(payload + b"\n")
    rows = [
        {
            "case_id": row["case_id"],
            "case_key": row["case_key"],
            "status": row["status"],
            "family": row["family"],
            "gtin": row["gtin"],
            "location_key": row["location_key"],
            "zone_key": row["zone_key"],
            "lot_id": row["lot_id"] or "",
            "detection_at": row["detection_at"],
            "first_seen": row["first_seen"] or "",
            "finalized_at": row["finalized_at"] or "",
            "provisional": row["provisional"],
            "unresolved": row["unresolved"],
            "matched": row["matched"],
            "matched_episode_id": row["matched_episode_id"] or "",
            "bucket": row["bucket"],
            "duplicate": row["duplicate"],
            "nearest_episode_id": row["nearest_episode_id"] or "",
            "nearest_episode_archetype": row["nearest_episode_archetype"] or "",
            "nearest_episode_started_at": row["nearest_episode_started_at"] or "",
            "gtin_match": row["compatibility"]["gtin"],
            "family_match": row["compatibility"]["family"],
            "location_match": row["compatibility"]["location"],
            "time_match": row["compatibility"]["time"],
            "failure_reason": row["failure_reason"],
        }
        for row in report["cases"]
    ]
    write_parquet(out_dir / DIAGNOSTICS_CASES, _CASE_COLUMNS, rows)
    manifest = {
        "schema": report["schema"],
        "counts": report["buckets"],
        "reconciliation": report["reconciliation"],
        "diagnostics_hash": sha256_hex(payload),
        "files": [DIAGNOSTICS_JSON, DIAGNOSTICS_CASES, DIAGNOSTICS_MARKDOWN],
    }
    (out_dir / DIAGNOSTICS_MANIFEST).write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (out_dir / DIAGNOSTICS_MARKDOWN).write_text(_markdown(report) + "\n", encoding="utf-8")
    return {
        "diagnostics": out_dir / DIAGNOSTICS_JSON,
        "cases": out_dir / DIAGNOSTICS_CASES,
        "manifest": out_dir / DIAGNOSTICS_MANIFEST,
        "markdown": out_dir / DIAGNOSTICS_MARKDOWN,
    }


__all__ = [
    "BUCKETS",
    "DIAGNOSTICS_CASES",
    "DIAGNOSTICS_JSON",
    "DIAGNOSTICS_MANIFEST",
    "DIAGNOSTICS_MARKDOWN",
    "CaseDiagnostic",
    "UnmatchedBucket",
    "case_key",
    "classify_cases",
    "diagnose",
    "disposition_audit",
    "duplicate_measurement",
    "family_contribution",
    "fn_coverage",
    "reconcile",
    "write_diagnostics",
]
