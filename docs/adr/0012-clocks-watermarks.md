# ADR-0012 — Two clocks, tick ownership, watermarks and source health

**Status:** Accepted
**Date:** 2026-12-06
**Companions:** Architecture §4.1, §4.6; ADR-0004

## Context

Phase 1 let the simulator emit ticks. Phase 2 must make event time authoritative under
lateness, disorder and source outages. Tick ownership, watermark math and health transitions
must be fixed before implementation so two writers cannot mint competing time.

## Decision

1. **The clock module owns tick emission.** Ticks use `source_id = "clock"`,
   `source_seq = tick_index`, are aligned to the run start and configured interval, start at
   index 0 and increase by one. The simulator supplies time and data events only.

2. **Two clocks are explicit.** `SystemClock` is live infrastructure time; `SimulatorClock`
   is the deterministic demo/eval clock; `ReplayClock` advances only to recorded event time.
   Domain decisions never read a wall clock.

3. **Per-source watermarks are the barrier.** `source_watermark = max(occurred_at) -
   allowed_lateness` over events and heartbeats. The global watermark is the minimum over
   active, non-`DATA_GAP` sources. A data source with no first event is excluded. The clock
   source is active from its first tick and never refreshes a data source's last-seen time.

4. **Source health is tick-driven.** `UNKNOWN → HEALTHY/SLOW → DATA_GAP → HEALTHY`.
   `SLOW` means older than the expected heartbeat cadence but within `max_idle`; `DATA_GAP`
   means older than `max_idle` and is excluded from the watermark. A gap record opens and
   closes with the state transition. Events after a gap are late/correction inputs, never
   dropped.

5. **A dead source cannot raise an inventory alarm.** Innate putaway alarms require a source
   that is not `DATA_GAP`.

6. **Policy defaults are frozen in config.** `configs/policy/sources.v1.yaml` and
   `obligations.v1.yaml` carry version strings and a config hash. Allowed lateness defaults to
   15 minutes, scanner idle to 30 minutes and the tick interval to one minute.

## Consequences

- Replay of a log with ticks reproduces the same tick set; no tick is minted during replay.
- Tick-driven obligation deadlines work when no data event arrives.
- An outage is an operations data-quality signal, not evidence of missing stock.
- A source that resumes after `max_idle` takes the correction path.
