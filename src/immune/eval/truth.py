"""Truth episodes and truth hashing (Phase 3, TR2-TR6).

Two episode sources are kept honest and separate:

* ``injection`` — one guaranteed episode per injected failure, from the injection window;
* ``divergence`` — contiguous physical-vs-record divergences found by sweeping the two
  balance ledgers at the tick grid. A divergence that overlaps an injected episode on the
  same GTIN/lot/location is folded into that injection episode instead of double-counting.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from decimal import Decimal

from immune.application.canonical import canonical_json, sha256_hex
from immune.domain.evaluation import (
    BalanceField,
    BalanceMutation,
    Episode,
    EpisodeArchetype,
    EpisodeSource,
    EvaluationScenario,
    Injection,
    MutationSource,
    PhysicalBalanceRow,
    Severity,
    TolerancePolicy,
    episode_id_for,
    episodes_from_injections,
)
from immune.domain.time import ensure_utc

_QUANTITY = Decimal("0.001")


def _q(value: Decimal) -> Decimal:
    return value.quantize(_QUANTITY)


def truth_hash(injections: Iterable[Injection], episodes: Iterable[Episode]) -> str:
    """Stable SHA-256 over the canonical truth rows, excluding generated_at."""
    payload = {
        "injections": [
            injection.canonical_dict()
            for injection in sorted(injections, key=lambda row: str(row.injection_id))
        ],
        "episodes": [
            episode.canonical_dict()
            for episode in sorted(episodes, key=lambda row: str(row.episode_id))
        ],
    }
    return sha256_hex(canonical_json(payload))


def _severity(value_cents: int) -> Severity:
    if value_cents >= 50_000:
        return Severity.HIGH
    if value_cents >= 10_000:
        return Severity.MEDIUM
    return Severity.LOW


def _ceil_tick(value: datetime, start: datetime, tick_minutes: int) -> datetime:
    elapsed = int((value - start).total_seconds() // 60)
    remainder = elapsed % tick_minutes
    if remainder == 0:
        return start + timedelta(minutes=elapsed)
    return start + timedelta(minutes=elapsed + tick_minutes - remainder)


def _floor_tick(value: datetime, start: datetime, tick_minutes: int) -> datetime:
    elapsed = int((value - start).total_seconds() // 60)
    return start + timedelta(minutes=(elapsed // tick_minutes) * tick_minutes)


def _overlaps(
    left_start: datetime,
    left_end: datetime,
    right_start: datetime,
    right_end: datetime,
) -> bool:
    return left_start < right_end and right_start < left_end


def _compatible_location(left: str, right: str, zones: Mapping[str, str]) -> bool:
    if left == right:
        return True
    if zones.get(left) == right or zones.get(right) == left:
        return True
    return zones.get(left) is not None and zones.get(left) == zones.get(right)


def compute_all_truth_episodes(
    *,
    scenario: EvaluationScenario,
    initial_balances: tuple[PhysicalBalanceRow, ...],
    mutations: tuple[BalanceMutation, ...],
    injections: tuple[Injection, ...],
    tolerances: TolerancePolicy,
    zones: Mapping[str, str],
) -> tuple[Episode, ...]:
    """Injection episodes plus physical/record divergence episodes, deduplicated."""
    injection_episodes = list(
        episodes_from_injections(injections, tolerances, run_end=scenario.run_end)
    )
    divergence = _divergence_episodes(
        scenario=scenario,
        initial_balances=initial_balances,
        mutations=mutations,
        tolerances=tolerances,
        injection_episodes=injection_episodes,
        zones=zones,
    )
    rows = injection_episodes + divergence
    rows.sort(key=lambda row: (row.started_at, str(row.episode_id)))
    return tuple(rows)


def _divergence_episodes(
    *,
    scenario: EvaluationScenario,
    initial_balances: tuple[PhysicalBalanceRow, ...],
    mutations: tuple[BalanceMutation, ...],
    tolerances: TolerancePolicy,
    injection_episodes: list[Episode],
    zones: Mapping[str, str],
) -> list[Episode]:
    keys: dict[tuple[str, str, str], list[BalanceMutation]] = {}
    for mutation in mutations:
        keys.setdefault(mutation.key, []).append(mutation)
    initial = {(row.gtin, row.location_id, row.lot_id): row for row in initial_balances}
    episodes: list[Episode] = []
    for key in sorted(keys):
        by_time: dict[datetime, list[BalanceMutation]] = {}
        for mutation in keys[key]:
            by_time.setdefault(ensure_utc(mutation.occurred_at), []).append(mutation)
        opening = initial.get(key)
        physical = _q(opening.qty if opening else Decimal("0.000"))
        observed = physical
        allocated = Decimal("0.000")
        open_start: datetime | None = None
        open_archetype: EpisodeArchetype | None = None
        open_value = 0
        for at in sorted(by_time):
            if (
                open_start is not None
                and _divergence_condition(physical, observed, allocated, tolerances) is None
            ):
                ended = _floor_tick(at, scenario.start, scenario.tick_minutes)
                if ended > open_start:
                    episodes.append(
                        _divergence_episode(
                            scenario=scenario,
                            tolerances=tolerances,
                            key=key,
                            started_at=open_start,
                            ended_at=ended,
                            archetype=open_archetype or EpisodeArchetype.QUANTITY_MISMATCH,
                            value_cents=open_value,
                        )
                    )
                open_start = None
                open_archetype = None
                open_value = 0
            for mutation in by_time[at]:
                if mutation.field is BalanceField.ON_HAND:
                    if mutation.source is MutationSource.PHYSICAL:
                        physical = _q(physical + mutation.delta)
                    else:
                        observed = _q(observed + mutation.delta)
                elif mutation.source is MutationSource.OBSERVED:
                    allocated = _q(allocated + mutation.delta)
            condition = _divergence_condition(physical, observed, allocated, tolerances)
            if condition is None and open_start is not None:
                ended = _floor_tick(at, scenario.start, scenario.tick_minutes)
                if ended > open_start:
                    episodes.append(
                        _divergence_episode(
                            scenario=scenario,
                            tolerances=tolerances,
                            key=key,
                            started_at=open_start,
                            ended_at=ended,
                            archetype=open_archetype or EpisodeArchetype.QUANTITY_MISMATCH,
                            value_cents=open_value,
                        )
                    )
                open_start = None
                open_archetype = None
                open_value = 0
            if condition is not None and open_start is None:
                candidate = _ceil_tick(at, scenario.start, scenario.tick_minutes)
                if candidate < scenario.run_end:
                    open_start = candidate
                    open_archetype = condition
                    open_value = max(
                        1,
                        int(
                            _divergence_quantity(physical, observed, allocated)
                            * scenario.demand.unit_value_cents
                        ),
                    )
        if open_start is not None:
            episodes.append(
                _divergence_episode(
                    scenario=scenario,
                    tolerances=tolerances,
                    key=key,
                    started_at=open_start,
                    ended_at=scenario.run_end,
                    archetype=open_archetype or EpisodeArchetype.QUANTITY_MISMATCH,
                    value_cents=open_value,
                )
            )
    filtered: list[Episode] = []
    for episode in episodes:
        overlaps_injection = any(
            candidate.gtin == episode.gtin
            and (candidate.lot_id or "") == (episode.lot_id or "")
            and _compatible_location(candidate.location_key, episode.location_key, zones)
            and _overlaps(
                candidate.started_at,
                candidate.ended_at,
                episode.started_at,
                episode.ended_at,
            )
            for candidate in injection_episodes
        )
        if not overlaps_injection:
            filtered.append(episode)
    return filtered


def _divergence_quantity(physical: Decimal, observed: Decimal, allocated: Decimal) -> Decimal:
    return max(
        abs(_q(physical - observed)),
        max(Decimal("0.000"), _q(allocated - min(physical, observed))),
    )


def _divergence_condition(
    physical: Decimal,
    observed: Decimal,
    allocated: Decimal,
    tolerances: TolerancePolicy,
) -> EpisodeArchetype | None:
    if tolerances.quantities_diverge(physical, observed):
        return EpisodeArchetype.QUANTITY_MISMATCH
    if allocated > observed + tolerances.quantity_bound(observed):
        return EpisodeArchetype.NEGATIVE_AVAILABLE
    return None


def _divergence_episode(
    *,
    scenario: EvaluationScenario,
    tolerances: TolerancePolicy,
    key: tuple[str, str, str],
    started_at: datetime,
    ended_at: datetime,
    archetype: EpisodeArchetype,
    value_cents: int,
) -> Episode:
    gtin, location, lot = key
    return Episode(
        episode_id=episode_id_for(
            scenario.run_id,
            archetype,
            started_at,
            f"{gtin}:{location}:{lot}:{archetype.value}",
        ),
        run_id=scenario.run_id,
        archetype=archetype,
        source=EpisodeSource.DIVERGENCE,
        gtin=gtin,
        location_key=location,
        lot_id=lot,
        started_at=started_at,
        ended_at=ended_at,
        severity=_severity(value_cents),
        value_at_risk_cents=value_cents,
        tolerance_version=tolerances.version,
    )


def episode_counts(episodes: Iterable[Episode]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for episode in episodes:
        counts[episode.archetype.value] = counts.get(episode.archetype.value, 0) + 1
    return dict(sorted(counts.items()))


def injections_by_archetype(injections: Iterable[Injection]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for injection in injections:
        counts[injection.archetype.value] = counts.get(injection.archetype.value, 0) + 1
    return dict(sorted(counts.items()))


__all__ = [
    "compute_all_truth_episodes",
    "episode_counts",
    "injections_by_archetype",
    "truth_hash",
]
