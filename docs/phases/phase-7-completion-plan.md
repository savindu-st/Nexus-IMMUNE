# Phase 7 — Completion Plan (functional gate, edge cases deferred)

**Version 1.0** · **2026-12-09**

| Field | Value |
|---|---|
| Status | **Execution plan** — calibration and powered holdout are evaluated; this plan closes the remaining gate items with minimal functional implementations |
| Parent plan | [`phase-7-evaluation-at-scale.md`](phase-7-evaluation-at-scale.md) |
| Current evidence | [`phase-7-report.md`](phase-7-report.md) |
| Code baseline | `17dd1f1` + uncommitted report-only fixes and regenerated protocol |
| Holdout | Opened and evaluated once on 2026-12-09; **no post-unseal tuning** |

## 1. Objective and definition of done

Make Phase 7 **functionally complete** and gate-ready without expanding into Phase 8 product
work. “Complete” means:

1. Every Phase 7 exit-gate item has an explicit `pass`, `fail`, `finding` or `not_run` in
   `gates.json` and the report.
2. The primary precision **failure** and profile-B shift **finding** are published unchanged;
   no tuning, threshold change or matcher change after the unseal.
3. The mandatory secondary evidence is produced with minimal implementations:
   calibration Brier, count efficiency, ablations, legitimate/variant controls, learning
   scale, chaos, archive/DLQ/rebuild, performance and reproducibility.
4. `make verify-phase7` passes as a single target on the reference environment; Compose and
   branch protection are recorded.
5. The final report is signed off. A negative result is a complete result, not a reason to
   reopen the holdout.

Out of scope for this plan: new detector families, new event types, new UI/API features,
real-WMS writes, online projection swap, multi-warehouse/broker/multi-tenant work and the
learning-holdout unseal.

## 2. Current state

| Item | State |
|---|---|
| Protocol | Bound at `8ba543a9…`, code `17dd1f1`; uncommitted |
| Calibration/self/shift | Complete, 14/14; precision **0.678452**, recall **0.847500** |
| Powered holdout | Opened/evaluated once; primary precision **0.665049** (fail), recall **0.856250** (pass) |
| Profile-B holdout | Precision **0.548293**, recall **0.786458**; precision drop **11.68 points** (finding) |
| Replication | 2031 precision 0.664216 / recall 0.846875; 2032 0.664269 / 0.865625 |
| Gates passing | recall, latency, design effect/ESS, negative controls, safety, truth isolation |
| Gates failing/finding | primary precision **fail**; distribution shift **finding** |
| Gates `not_run` | calibration Brier, count efficiency, ablations, learning scale, chaos, recovery, performance, reproducibility |
| DB | Migration `0018`, `migrate-check`, **84 DB tests** pass |
| Replay | `replay_equal=true` |
| Docker | DB-restart drill passed; notification-loss/WMS-ack-loss `not_run` |
| Tree | Code/report fixes and regenerated protocol uncommitted |

## 3. Work packages

### C1 — Gate/report correctness (P0, ~0.5 day)

**Why:** the current `gates.json` still says `not_run` for items that have data or can be
computed, and the final report must be generated from machine-readable evidence.

Tasks:

1. **Calibration Brier gate.** In the campaign evaluation, compute the selected arm's pooled
   calibrated Brier and the uncalibrated family-prior Brier on the holdout cells. Pass
   `{"calibrated_brier", "uncalibrated_brier"}` to `build_gates`. Add a known-population unit
   test proving the gate is `pass` only when calibrated ≤ uncalibrated.
2. **Holdout shift gate.** The profile-B shift is already computed; assert the gate is
   `finding` above the 10-point precision limit and add a unit test.
3. **Gate completeness test.** Fail CI if a mandatory gate key is absent or defaults to
   `pass` without evidence.
4. **Regenerate** `pooled.json`, `pooled.md`, `gates.json` and `campaign_manifest.json` with a
   reporting-only holdout pass (all cells reused). No rescan, no unseal.

Acceptance:

```bash
uv run pytest tests/unit/test_phase7_statistics.py tests/unit/test_phase7_campaign.py -q
# gates.json has no missing mandatory keys; calibration_brier is pass/fail, shift is finding
```

### C2 — Ablations and controls (P1, ~0.5 day)

**Why:** the ablation gate and variant/legitimate controls are still `not_run`.

Tasks:

1. Run the pre-registered ablation arms on the calibration seeds:
   ```bash
   uv run python -m immune.eval campaign \
     --sections calibration,ablation --workers 3 --resume --out artifacts
   ```
2. Report every arm with the existing sign-test + Holm–Bonferroni summary; a non-improving
   increment is reported as not earning its place and disabled/tagged.
3. Run the injection-free legitimate set with zero noise and profile noise:
   - zero truth episodes and zero cases with zero noise;
   - any profile-noise false alarm is a finding.
4. Produce the minimal held-out-variant table from the existing injection parameter tags.
   Do not add event or truth fields; variants are a report dimension only.

Acceptance:

- `gates.json` ablation status `pass` or `finding`, with `multiplicity.alpha=0.05`.
- Legitimate zero-noise result: zero truth episodes, zero cases.
- Variant table has one row per tag and no new contract fields.

### C3 — Count efficiency (P1, ~0.5 day)

**Why:** the count-efficiency gate is `not_run`.

Tasks:

1. Run the equal-budget triage curve on the powered calibration scenario for seeds
   `101`, `102`, `103` at budget points `0.00`, `0.05`, `0.10`, `0.20`.
2. Compute the relative value gain versus the ABC anchor and the bootstrap interval.
3. Write one machine-readable summary for the gate evaluator. Do not add a new gate.

Acceptance:

- Gate `count_efficiency` is `pass` if the point gain ≥ 0.10 and CI lower bound > 0,
  otherwise `fail`; a negative finding is published unchanged.

### C4 — Learning scale (P1, ~0.5 day)

**Why:** the learning scale result is `not_run`, and the learning holdout remains sealed.

Tasks:

1. Run learning-on, frozen and strong-baseline on the powered calibration/self scenarios.
2. Do **not** open the learning holdout. Label the result **calibration-only exploratory**.
3. Record the dedicated-learning-worker decision as deferred under ADR-0030 unless measured
   load misses the day-boundary target.

Acceptance:

- Report clearly says `exploratory=true`, `learning_holdout=sealed`.
- Gate `learning_scale` is `finding`/`pass` for a published exploratory result, not a fake
  holdout pass.

### C5 — Archive, DLQ and projection rebuild (P1, ~2 days)

**Why:** the recovery gate is `not_run` and the plan still lacks a real DLQ reprocess and a
headless rebuild.

Tasks:

1. **Archive/restore/retention on PostgreSQL.** Archive a closed range, verify SHA, restore
   into a replay database, and compare canonical action-log/state hashes.
2. **Retention dry-run/apply** with the maintenance credential; verify archive coverage and
   that `immune_app` still has no DELETE.
3. **DLQ replay — done.** `--reprocess` loads the event at the dead-letter offset, verifies
   the payload hash, replays the log through a fresh engine and records the replay state
   hash; resolved rows return `already_applied` and poison stays open with an attempt count.
4. **Projection rebuild.** Add `immune-maintenance rebuild` to replay from offset zero into a
   fresh runtime/schema and compare the state hash. No online swap.
5. **Phase 2 follow-ups — done.** `BOUND_EXCEEDED` and the literal
   kill-between-snapshot-and-cursor fault injection are exercised by tests.

Acceptance:

- `ops.recovery_drill` rows: archive/restore, retention, DLQ, rebuild, replay equality.
- Restore/rebuild hashes equal the reference; DLQ poison stays visible.
- `make test-phase7` includes the in-process recovery tests; DB tests pass.

### C6 — Chaos (P1, ~1 day)

**Why:** notification-loss and WMS-ack-loss are the only missing chaos drills; load is not
recorded.

Tasks:

1. **Notification loss:** drop notifications in a test double and prove the safety poll
   catches up without a stall. Record a `notify_fallback` metric.
2. **WMS acknowledgement loss:** use the deterministic stub to apply a write and lose the
   acknowledgement; prove `control.unknown`, query-before-retry, one command per approval and
   reconciliation closure.
3. **Bounded load — deferred 2026-12-09 by owner.** Run 50× and 100× the reference event
   rate for a short burst; record throughput, p95 latency, backpressure (`429`/`503`), DLQ
   depth and memory. No acknowledged event loss.
4. **Docker DB restart:** already passed; keep the evidence.
5. `scripts/phase7_chaos.sh` must record each drill as `pass`/`not_run`; never claim a full
   pass for an unrun drill.

Acceptance:

- `chaos.json` has each drill status; in-process tests pass; Docker drills either pass or are
  explicitly `not_run` with the reason.

### C7 — Performance (P2, ~0.5 day)

**Why:** the full reference workload is not measured.

Tasks:

1. Wire `configs/scenarios/eval_reference_120d.yaml` into the timing command.
2. Measure generation, tick processing, features, scoring, cases, metrics, Parquet and
   hashing; record event/tick counts, memory, CPU and host.
3. If >600 s, publish the measured finding, bottleneck and remediation decision. Do not claim
   the target without a run.

Acceptance:

- Report has actual counts, seconds and memory; semantic/golden hashes unchanged.

### C8 — Commit, gate and sign-off (P0, ~0.5 day)

Tasks:

1. Commit the current report-only fixes, regenerated protocol, unseal documentation and tests.
2. Run, as a single target on the reference environment:
   ```bash
   make migrate-check
   make test-db-invariants
   make verify-phase7
   make verify-replay
   ```
3. Build and probe `immune:phase7` Compose; record healthy services, `0018 (head)`, API/UI/
   metrics and audit verification. Record `not_run` if Docker is unavailable.
4. Enable branch-protection checks `lint`, `typecheck`, `unit`, `property`, `contract`,
   `golden`, `db`, `eval`, `detection`, `triage`, `learning`, `recovery`, `perf`, `phase7`,
   `replay`, `compose`, `security`.
5. Update `docs/phases/phase-7-report.md` and `progress.md`; sign the gate and record the
   continue/cut decision for detection — **done 2026-12-09: continue**.

Acceptance:

- `make verify-phase7` passes; every gate has a status; report is signed; no open mandatory
  item is silently omitted.

## 3.1 Execution status (2026-12-09)

| Package | Status | Evidence |
|---|---|---|
| C1 gate/report correctness | **Done** | Calibration Brier **pass** (0.240783 vs 0.249866); shift gate **finding**; mandatory-gate test; holdout report regenerated |
| C2 ablations/controls | **Done** | Ablation gate **pass**; adaptive arms worse and none survive Holm; clean legitimate run 0 cases; profile-noise legitimate 3 cases (finding); variant tag table with named variants `not_run` |
| C3 count efficiency | **Done — negative finding** | Triage relative value gain **−33.86%** (CI −56.76% to −12.04%); gate fails |
| C4 learning exploratory | **Done** | Learning/frozen/strong-baseline identical; learning holdout sealed; `exploratory=true` |
| C5 recovery | **Done** | Archive/restore/retention verified; fresh-DB restore inserted 278 events at offsets 8723–9000; headless rebuild matches `1cbc0245…` over 1,560 events; DLQ engine reprocess resolves `replayed`/`already_applied` with poison visible; `BOUND_EXCEEDED` and literal kill-between-snapshot-and-cursor drills pass |
| C6 chaos | **Partial — owner deferral** | Notification safety-poll test passes; WMS-ack loss covered by Phase 5 control test; `immune:phase7` Compose healthy and PostgreSQL restart passes. 50×/100× load and Docker notification/WMS-ack drills deferred 2026-12-09; gate explicitly partial, not a full pass |
| C7 performance | **Done — finding** | 4,378.983 s (72.98 min), 122,893 events, 172,801 ticks; 600 s target missed |
| C8 commit/gate | **Done** | Non-DB **355**, DB **87**, unit **195**, Phase 7 **29**, chaos **2**, `migrate-check` head `0018`, replay equal; `immune:phase7` healthy with API/UI/metrics probes; `make verify-phase7` passed as a single target; report signed off and completion work committed on `dev` |

## 4. Sequencing

```text
C1 reporting/gates
   |
C2 ablations/controls --- C3 count efficiency --- C4 learning exploratory
   |                                              |
   +------------------ C5 recovery --------------+
   |                                              |
   +------------------ C6 chaos -----------------+
   |                                              |
   +------------------ C7 performance -----------+
                                                  |
                                               C8 gate/sign-off
```

C1 must finish before C8 because it generates the final gate files. C2–C7 can run in
parallel after C1. C5 and C6 need PostgreSQL/Docker; if Docker is unavailable, they are
recorded `not_run` and the gate is explicitly partial.

## 5. Gate matrix

| Exit-gate item | Closed by |
|---|---|
| Protocol frozen/holdout one-time unseal | Done; C8 commits records |
| Deterministic campaign/replay | Done, C1/C8 rerun |
| Primary precision, recall, latency | Done: primary **fail**, recall **pass**; publish unchanged |
| Safety/evidence/no identifiers | Done; C8 privacy checks |
| Count efficiency | C3 |
| Calibration Brier | C1 |
| Design effect/ESS | Done |
| Distribution shift | Done: **finding**; C1 asserts gate |
| Variants, legitimate patterns, negative controls | C2; controls done |
| Ablations + Holm | C2 |
| Learning scale/exploratory status | C4 |
| Triage curve with CIs | C3 |
| Stress/chaos | C6 |
| Archive/retention/DLQ/rebuild | C5 |
| Projection rebuild/equality | C5 |
| Performance | C7 |
| Campaign manifest/verify-replay | Done; C8 rerun |
| `make verify-phase7`, Compose, CI | C8 |
| Phase 7 report/sign-off | C8 |

## 6. Deferred edge cases (explicit)

These are deliberately not part of this completion plan:

- V-detector and clonal-selection evolution.
- Full physical/observed lot-expiry ledger.
- Online/zero-downtime projection swap.
- Real-WMS reads/writes, OIDC, TLS, secret manager, PITR/backup.
- Learning-holdout unseal and production online audit scheduler.
- Object-store archive backend, multi-warehouse, broker, multi-tenant routing.
- Exotic noise/sensitivity sweeps beyond profile A/B, held-out variants and the legitimate
  set.
- New detector families, new archetypes and any event/OpenAPI contract change.
- New product UI or API read models.

Deferred items are not silently marked pass; they stay out of the Phase 7 gate or are listed
as limitations in the report.

## 7. Risks and controls

| Risk | Control |
|---|---|
| Post-unseal tuning | Holdout is read-only; C1–C7 only report/ops work; no threshold/matcher/config change |
| Gate accidentally defaults to pass | C1 gate-completeness test; every missing check is `not_run` |
| Recovery drill mutates the original run | Restore/rebuild into fresh/replay database; never mutate original |
| DLQ replay hides poison | Attempt count, `poison` resolution, keep open, audit |
| Docker unavailable | In-process tests; Docker drills recorded `not_run`; gate partial |
| Performance target missed | Publish measured finding and remediation, not a hidden pass |
| Report drift | Generate `pooled.json`/`gates.json` from machine-readable cells; no hand edits |

## 8. First actions

1. Commit the current regenerated protocol and report-only fixes (explicit owner request).
2. Implement C1 Brier and gate-completeness tests; regenerate the holdout report.
3. Start C2 ablation/legitimate-variant evidence and C3 triage curve in parallel.
4. Run C5/C6 on PostgreSQL/Docker while C2–C4 run.
5. Measure C7; then run C8 and sign the report.
