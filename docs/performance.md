# Performance and Profiling

**Status:** Reference-workload target remains a published **finding**; the 14-day budget is in
CI. `docs/architecture.md` §12 and the Phase 7 report remain normative for the workload and
gate. This page records the post-Phase 8 performance lane (C1/C2/C3/C7).

## 1. Target and rules

- 120-day reference workload: `122,893` events + `172,801` ticks, target **≤ 600 s**.
  Phase 7 measured `4,378.983 s`; the target is not claimed unless a re-run passes.
- A performance-only change must not change the action-log or state hash. Golden hashes and
  `make verify-replay` are mandatory; a hash change blocks the result.
- In-memory and PostgreSQL paths are measured separately. The in-memory 120-day target is not
  production throughput evidence.
- The 14-day/100-SKU slice is the CI regression guard: three runs, median, generous budget.

## 2. Profile recipe

`scripts/profile_eval.py` runs the deterministic in-memory harness and records wall time,
event/tick counts, peak traced memory, top cumulative functions and scaling:

```bash
uv run python scripts/profile_eval.py --days 7 --days 14 --sku-count 100 --tick-minutes 1
uv run python scripts/profile_eval.py \
  --scenario configs/scenarios/eval_reference_120d.yaml \
  --out artifacts/reports/improvements/C1/<timestamp>/profile.json
```

The profile never touches PostgreSQL, the API or live metrics. `cProfile` adds substantial
overhead; use the plain test for the budget and the profile for the hot-path ranking.

## 3. Changes in this lane

- **C2 — event-log cursor.** `InMemoryEventLog.read_events` slices by the dense append offset
  (`offset == index + 1`) instead of scanning from zero on every call. A non-contiguous log
  falls back to the `offset > after_offset` filter. Contract unchanged.
- **C3 — obligation deadline heap.** The tick path keeps open putaway obligations in a lazy
  heap keyed by `(deadline, obligation_id)`, pops only due entries, validates them against the
  current state and re-queues data-gap entries. Closed obligations are skipped on pop; restore
  and correction rebuilds rebuild the heap. Alarm order and exactly-once behavior are
  unchanged.
- **C7 — 14-day budget.** `tests/perf/test_improvement_perf_budget.py` uses the
  `perf_budget` marker, three runs and `tests/perf/perf_budget.json`. `make eval-perf-14d`,
  `make test-perf-budget` and the CI `perf-budget` job expose the same slice.

Measured on 2026-12-12 (Linux x86_64, 16 vCPU, 15 GiB, Python 3.12.16): runs
`16.653 s`, `18.275 s`, `18.067 s`; median **18.067 s**; budget **60 s** (3.3× the measured
median to absorb shared-runner variance). The budget still rejects the previous quadratic
path.

## 4. Reference re-run

`make eval-perf-reference` runs the 120-day scenario. The result is `pass` only when the
measured wall time is ≤ 600 s and the action-log/state hashes match the reference. If the run
is not executed, the performance gate is `not_run`, never inferred from the 14-day slice. The
latest attempt and any `not_run` reason are recorded in
`artifacts/reports/improvements/C7/` and `progress.md`.

The 2026-12-12 reference run completed:

| Field | Value |
|---|---|
| Evaluation | **2,013.796 s** (33.56 min) |
| Generation | **252.033 s** |
| Total | **2,265.829 s** (37.76 min) |
| Workload | 122,893 events + 172,801 ticks |
| Throughput | 6.810 ms/event including ticks |
| Phase 7 reference | 4,378.983 s evaluation + 269.825 s generation |
| Change | **2.17× faster** evaluation; still **3.36×** above the 600 s target |
| Gate | **finding** — the 600 s target is missed |
| Action-log hash | `1433c42fb9467ecea14b477f57cfd1cb99cb869e669f6b622ff284984c7c1dfe` |

Phase 7 did not publish the reference action-log hash, so a direct hash match against that
run is not possible. Behavior preservation is evidenced by the golden hashes and
`replay_equal=true`; the C2/C3 changes do not alter the action log or state. The run is a
performance-only workload and its 773 unresolved cases / 0 TP on 8 injection episodes are not
a C7 gate.

A revalidation on 2026-12-12 measured **2,025.863 s** evaluation and **4.776 s** generation on
the same workload, with the same action-log hash
`1433c42fb9467ecea14b477f57cfd1cb99cb869e669f6b622ff284984c7c1dfe` and
**6.851 ms/event**. The 12.067 s difference from the previous run is host variance; the 600 s
target is still missed. This is a confirmatory revalidation, not a new gate or a detection
result.

## 5. Known limits

- `cProfile` overhead dominates the profiling run; use it for ranking, not the budget.
- The 120-day simulator generation is also wall-clock work; report generation and evaluation
  separately.
- PostgreSQL persistence, connection pooling and production ingestion throughput are outside
  this lane. C6 is deferred until production ingestion is the bottleneck.
