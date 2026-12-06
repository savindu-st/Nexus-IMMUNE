"""Deterministic case-to-episode matcher (Phase 3, MAT2-MAT5).

Rules, in order:

1. GTIN must match.
2. Location must be exact, or one side must be a zone that contains the other.
3. The archetype families must be compatible.
4. Detection must fall inside the pre-episode grace and post-episode grace windows.
5. Candidate pairs are assigned deterministically by case detection time, episode start,
   case ID and episode ID. One case matches at most one episode and the primary metric
   matches at most one case per episode; extra cases are false positives.
6. ``SUPERSEDED`` cases are reported separately and are never false positives. Cases still
   unresolved at run end stay in the primary precision denominator and are reported.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from immune.domain.evaluation import (
    Episode,
    EpisodeArchetype,
    EvaluationCase,
    TolerancePolicy,
)
from immune.domain.time import ensure_utc

_CASE_FAMILY_TO_EPISODE: dict[str, frozenset[EpisodeArchetype]] = {
    "phantom_receipt": frozenset({EpisodeArchetype.PHANTOM_RECEIPT}),
    "wrong_location": frozenset({EpisodeArchetype.WRONG_LOCATION_PUTAWAY}),
    "sku_substitution": frozenset({EpisodeArchetype.SKU_SUBSTITUTION}),
    "negative_available": frozenset({EpisodeArchetype.NEGATIVE_AVAILABLE}),
    "duplicate_serial": frozenset({EpisodeArchetype.DUPLICATE_SERIAL}),
    "cold_chain": frozenset({EpisodeArchetype.COLD_CHAIN}),
    "expiry_drift": frozenset({EpisodeArchetype.EXPIRY_DRIFT}),
    "expiry_fefo": frozenset({EpisodeArchetype.EXPIRY_DRIFT}),
    "recurring_shrink": frozenset({EpisodeArchetype.RECURRING_SHRINK}),
    "missing_scan": frozenset({EpisodeArchetype.MISSING_SCAN, EpisodeArchetype.QUANTITY_MISMATCH}),
    "quantity_mismatch": frozenset(
        {EpisodeArchetype.MISSING_SCAN, EpisodeArchetype.QUANTITY_MISMATCH}
    ),
    "data_gap": frozenset(),
}


@dataclass(frozen=True, slots=True)
class Match:
    case_id: UUID
    episode_id: UUID
    detection_at: datetime
    episode_started_at: datetime
    latency_ms: int
    archetype: str
    location_key: str


@dataclass(frozen=True, slots=True)
class MatchTable:
    matches: tuple[Match, ...]
    unmatched_case_ids: tuple[UUID, ...]
    unmatched_episode_ids: tuple[UUID, ...]
    superseded_case_ids: tuple[UUID, ...]
    data_gap_case_ids: tuple[UUID, ...]

    @property
    def matched_case_ids(self) -> frozenset[UUID]:
        return frozenset(match.case_id for match in self.matches)

    @property
    def matched_episode_ids(self) -> frozenset[UUID]:
        return frozenset(match.episode_id for match in self.matches)


def family_compatible(case_family: str, episode: Episode) -> bool:
    allowed = _CASE_FAMILY_TO_EPISODE.get(case_family)
    if allowed is None:
        return case_family == episode.archetype.value
    return episode.archetype in allowed


def case_family_matches_archetype(case_family: str, archetype: EpisodeArchetype) -> bool:
    allowed = _CASE_FAMILY_TO_EPISODE.get(case_family)
    if allowed is None:
        return case_family == archetype.value
    return archetype in allowed


def location_compatible(
    case_location: str,
    episode_location: str,
    zones: Mapping[str, str],
    *,
    mode: str,
) -> bool:
    if case_location == episode_location:
        return True
    if mode == "exact":
        return False
    case_zone = zones.get(case_location, case_location if case_location.startswith("ZONE-") else "")
    episode_zone = zones.get(
        episode_location,
        episode_location if episode_location.startswith("ZONE-") else "",
    )
    if case_zone and case_zone == episode_zone:
        return True
    if mode == "zone":
        return bool(case_zone and case_zone == episode_location)
    return case_location == episode_zone or episode_location == case_zone


def _grace_ok(
    case: EvaluationCase,
    episode: Episode,
    tolerances: TolerancePolicy,
) -> bool:
    detected = ensure_utc(case.detection_at)
    started = ensure_utc(episode.started_at)
    ended = ensure_utc(episode.ended_at)
    return started - tolerances.pre_grace <= detected <= ended + tolerances.post_grace


def match_cases(
    cases: tuple[EvaluationCase, ...],
    episodes: tuple[Episode, ...],
    tolerances: TolerancePolicy,
    zones: Mapping[str, str],
) -> MatchTable:
    superseded = tuple(sorted(case.case_id for case in cases if case.superseded))
    data_gap = tuple(sorted(case.case_id for case in cases if case.archetype_family == "data_gap"))
    eligible_cases = [
        case for case in cases if not case.superseded and case.archetype_family != "data_gap"
    ]
    candidates: list[tuple[datetime, datetime, str, str, EvaluationCase, Episode]] = []
    for case in eligible_cases:
        for episode in episodes:
            if case.gtin != episode.gtin:
                continue
            if not family_compatible(case.archetype_family, episode):
                continue
            if not location_compatible(
                case.location_key,
                episode.location_key,
                zones,
                mode=tolerances.location_mode,
            ):
                continue
            if not _grace_ok(case, episode, tolerances):
                continue
            candidates.append(
                (
                    ensure_utc(case.detection_at),
                    ensure_utc(episode.started_at),
                    str(case.case_id),
                    str(episode.episode_id),
                    case,
                    episode,
                )
            )
    candidates.sort(key=lambda row: (row[0], row[1], row[2], row[3]))
    used_cases: set[UUID] = set()
    used_episodes: set[UUID] = set()
    matches: list[Match] = []
    for _detected, _started, _case_key, _episode_key, case, episode in candidates:
        if case.case_id in used_cases or episode.episode_id in used_episodes:
            continue
        used_cases.add(case.case_id)
        used_episodes.add(episode.episode_id)
        latency = int(
            (ensure_utc(case.detection_at) - ensure_utc(episode.started_at)).total_seconds() * 1000
        )
        matches.append(
            Match(
                case_id=case.case_id,
                episode_id=episode.episode_id,
                detection_at=ensure_utc(case.detection_at),
                episode_started_at=ensure_utc(episode.started_at),
                latency_ms=latency,
                archetype=episode.archetype.value,
                location_key=episode.location_key,
            )
        )
    matched_cases = {match.case_id for match in matches}
    matched_episodes = {match.episode_id for match in matches}
    return MatchTable(
        matches=tuple(matches),
        unmatched_case_ids=tuple(
            sorted(case.case_id for case in eligible_cases if case.case_id not in matched_cases)
        ),
        unmatched_episode_ids=tuple(
            sorted(
                episode.episode_id
                for episode in episodes
                if episode.episode_id not in matched_episodes
            )
        ),
        superseded_case_ids=superseded,
        data_gap_case_ids=data_gap,
    )


def case_episode_compatible(
    case: EvaluationCase,
    episode: Episode,
    tolerances: TolerancePolicy,
    zones: Mapping[str, str],
) -> bool:
    return (
        case.gtin == episode.gtin
        and family_compatible(case.archetype_family, episode)
        and location_compatible(
            case.location_key,
            episode.location_key,
            zones,
            mode=tolerances.location_mode,
        )
        and _grace_ok(case, episode, tolerances)
    )


__all__ = [
    "Match",
    "MatchTable",
    "case_episode_compatible",
    "case_family_matches_archetype",
    "family_compatible",
    "location_compatible",
    "match_cases",
]
