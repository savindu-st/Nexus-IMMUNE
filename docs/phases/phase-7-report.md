# Phase 7 — Evaluation at Scale: Report

**Date:** 2026-12-09 · **Status:** **Signed off 2026-12-09** by the project owner. The gate
was evaluated, not waived: primary precision **fails**, count efficiency **fails**, shift,
learning and performance are findings, and stress/chaos is partial by owner deferral. The
powered holdout was opened and evaluated once; failed and negative results are published
unchanged.

Parent plan: [`phase-7-evaluation-at-scale.md`](phase-7-evaluation-at-scale.md). Current
completion plan: [`phase-7-completion-plan.md`](phase-7-completion-plan.md). Normative
protocol: [`../evaluation-at-scale.md`](../evaluation-at-scale.md).

## 1. What is implemented

| Area | Implementation |
|---|---|
| Protocol | `configs/eval/phase7_protocol.v1.yaml`; pre-bind hash `84b99e43fc51fd2429b5b37313e8754bec6bb53bb7a0ad6405c5a66da7976921`; earlier bound hash `a2bbb17…` superseded before unseal; current bound hash `8ba543a9fd7c0901ffe8e9ef1889fe8470baa3f6b035c5e8e970817e1ee01cd8` (code `17dd1f1`) |
| Powered holdout | 6 datasets (seeds 2027/2031/2032 × profiles A/B), 320 eligible episodes each, 40 per archetype; regenerated under `17dd1f1`; **opened and evaluated once on 2026-12-09** |
| Campaign matrix | `configs/eval/phase7_campaign.v1.yaml`; smoke matrix in `phase7_campaign_smoke.v1.yaml` |
| Powered datasets | `eval_calibration_powered`, `eval_self_powered`, `eval_detection_holdout_powered`, `eval_reference_120d`, chaos noise profile |
| Holdout unseal | `open_detection_holdout`, one-way `DETECTION_UNSEAL.json`, access log, default refusal |
| Campaign runner | `immune/eval/campaign.py`, `immune-eval campaign`, spawn pool, sorted merge, resume, per-cell manifests; code version defaults to the bound holdout code and mismatches fail fast |
| Out-of-fold calibration | Five folds of two calibration seeds; final calibrator frozen in `artifacts/calibrators.json` |
| Pooled statistics | Wilson and two-level cluster bootstrap, design effect/ESS, Holm–Bonferroni, `pooled.json`/`pooled.md` |
| Gates | `gates.json` with `pass`/`fail`/`finding`/`not_run`; a missing check is never `pass` |
| Shift/controls | Profile-B report shape, held-out variant map hook, zero-noise legitimate set, random/shuffled/detector-free controls |
| Recovery | Migration `0018`, archive writer/restore, retention dry-run/apply, DLQ replay service, append-only `ops.recovery_drill` |
| Reproducibility | `campaign_manifest.json`, `campaign_manifest_hash`, `scripts/verify_replay.py`, `make verify-replay` |
| Ops | `immune-maintenance` CLI, `scripts/phase7_chaos.sh`, runbook sections |
| Docs/ADRs | ADR-0027..0030, `docs/evaluation-at-scale.md`, this report |

Migration head is **`0018`** in the repository and in the Compose PostgreSQL database.
`make test-db-invariants` passed **87/87**, including the three Phase 7 recovery tests and
the DLQ/kill drills.
`make migrate-check` also passed: `migrations applied cleanly; head=0018`.

## 2. Verification evidence (run in this environment)

| Check | Result |
|---|---|
| `uv run ruff check src tests scripts` | pass |
| `uv run ruff format --check src tests scripts` | pass (244 files) |
| `uv run mypy src` | pass (134 files) |
| `uv run lint-imports` | 6/6 contracts kept |
| `pytest -m "phase7 and not phase7_chaos"` | **29 passed** |
| `pytest -m phase7_chaos` | **2 passed** (chaos profile, deterministic action-log/state hashes) |
| `python scripts/verify_replay.py` | **exit 0**, `replay_equal=true` (sequential vs 2-worker pool) |
| `alembic upgrade head --sql` | **exit 0**; migration `0017 -> 0018` generated the recovery objects and grants |
| `pytest -m unit` | **195 passed** |
| `pytest -m contract` | **34 passed** |
| `pytest -m "detection or eval or triage or learning or recovery or perf"` | **132 passed** |
| `pytest -m "golden or api"` | **34 passed** |
| `pytest -m "not db and not compose"` | **355 passed**, 88 deselected |
| `make verify-phase7` (single target, host shell) | **pass**: `Phase 7 verification complete (detection holdout and Docker-only chaos are recorded separately).`; the operator reran it after the recovery-drill changes and reported the same completion line |
| `make security` (separate) | secret scan clean; `pip-audit` no known vulnerabilities |
| `make eval-scale-smoke` (separate) | exit 0; selected `innate_only` |
| `make test-db-invariants` (Compose PostgreSQL, head `0018`) | **87 passed** |
| DLQ engine reprocess (`--reprocess`) | **pass**: replayed 3 events to the offset, resolved `replayed`; repeat returned `already_applied`; changed payload stayed `poison` with attempts 1 |
| `BOUND_EXCEEDED` correction bound | **pass**: 8-day correction against a 1-day bound recorded `bound_exceeded=true` |
| Kill between snapshot and cursor | **pass**: literal `SIGKILL` left 0 partial snapshot rows, cursor at 5 and the last committed checkpoint restorable |
| `immune-eval holdout-prepare` (`17dd1f1`) | **passes: true**; six datasets, 320 eligible episodes each, 40 per archetype |
| `immune-eval holdout-bind` (`17dd1f1`) | six identities bound; protocol hash `8ba543a9…` |
| `make phase7-chaos` | `immune:phase7` built in 188.2 s, all services healthy; DB restart passed; notification/WMS-ack later recorded as deferred (`status: partial`) |
| Compose stack | `immune:phase7` rebuilt in 5.9 s, all services healthy; `alembic current` **`0018 (head)`**; API `/healthz`, `/readyz`, UI `/healthz` and `/metrics` probes passed |
| `pytest -m security` + secret scan | **4 passed**, secret scan clean |
| `scripts/phase7_chaos.sh` | exit 0; wrote `status=not_run`, `reason=docker_unavailable` (no drill claimed) |
| `immune-eval campaign` smoke | completed 2 calibration cells, selected `innate_only` |
| `immune-eval campaign` calibration/self/shift (`17dd1f1`) | **14/14 cells completed**; selected `innate_only`; calibrator `a1a48b37…` |
| `immune-eval campaign --holdout` (`17dd1f1`) | **17/17 tasks completed**, 6 holdout cells, no failed cells; primary precision **0.665049**, recall **0.856250** |
| `make migrate-check` | **pass**: `migrations applied cleanly; head=0018` |
| Holdout profile-B shift | precision **0.548293**, recall **0.786458**; precision drop **11.6755 points** (finding) |

`make verify-phase7` passes as a single target. The DLQ engine reprocess, `BOUND_EXCEEDED`
and kill-between-snapshot-and-cursor drills pass. The 50×/100× load and Docker
notification-loss/WMS-ack-loss drills are deferred by the 2026-12-09 owner scope decision, so
the stress/chaos gate is explicitly partial. The holdout was unsealed and evaluated once; the
learning holdout remains sealed.

## 3. Smoke campaign (not gate evidence)

Reduced matrix: `configs/eval/phase7_campaign_smoke.v1.yaml`, two demo seeds, two folds,
100 resamples. It exercises the same code path but is deliberately small.

- Campaign `campaign-3f8ee8e075dd5e83`; protocol hash at the time of the smoke run
  `84b99e43…76921` (before identity binding); matrix hash `3edd654d…db60`.
- Selected arm: **`innate_only`** (the same arm selected in Phase 4).
- Calibrator: `44607ceb41995816362977b87453b842d26ccd671a3c481d7af1821cb1b4ff8c`.
- Pooled precision **0.7619** (two-level cluster 95% **0.5417–0.9536**), recall **1.000**
  (cluster interval 1.000–1.000); 16 TP, 0 FP, 0 FN, 5 unresolved cases; 21 eligible
  cases and 16 injection episodes.
- Observed precision design effect **1.05**, ESS **20.0**; recall design effect **1.0**,
  ESS **16.0**; planning value 1.5.
- Brier **0.2175**; median latency 0 simulated hours.
- Gate status: primary precision **fail** (below 0.80); recall **pass**; latency **pass**;
  design effect **pass**; negative controls **pass**; calibration Brier **not_run**;
  count efficiency, distribution shift, ablations, learning scale, chaos, recovery,
  performance and reproducibility **not_run**; safety and truth isolation **pass**.
- The random-alarm control produced precision 0.0 on both cells; the detector-free control
  is empty by construction; shuffled-label Brier is 0.1304. None beats the real result in
  this smoke run.

The smoke precision failure is a **negative finding**, not a hidden pass. It is expected
from the Phase 4 demo slice and is not evidence about the powered holdout.

## 3.1 Calibration/self/shift campaign (completed)

The earlier `4af5a92` campaign was superseded before any holdout unseal because the code
version did not include the Phase 7 commits. Its result is retained as historical evidence
only. The current campaign is `campaign-7bba300ad99f5c8c` under committed code `17dd1f1`
and protocol `8ba543a9…`; it completed **14/14** cells.

- Selected arm: **`innate_only`**.
- Baseline: `080e36d6973733591bc9316c27000055ce22ac31e321babfd97318ec46da0d61`.
- Final calibrator: `a1a48b37c804bc0ac583c1afc6052c58a3f09e78fbefe6f2c557afa568a8c3ff`.
- Calibration precision: **0.678452** (two-level cluster 95% **0.659611–0.697185**);
  recall **0.847500** (**0.829167–0.865417**).
- Counts: 2034 TP, 0 FP, 366 FN, 964 unresolved, 2998 eligible cases and 2400 injection
  episodes. Precision excluding unresolved is 1.0; the unresolved cases are the entire
  precision gap and must remain visible.
- Design effect: precision **1.000334**, recall **1.000417**; ESS **2997** and **2399**;
  planning value 1.5. Not underpowered for the calibration target.
- Brier **0.241368**; median latency 0 simulated hours, p90 1 simulated hour.
- Shift: profile-B precision **0.572308**, recall **0.775000**; precision drop **0.106145**
  exceeds the pre-registered 0.10 limit and is a **finding**; recall drop 0.0725 is within
  the 0.15 limit.
- Calibration-side gates: primary precision **fail**, recall **pass**, latency **pass**,
  design effect **pass**, distribution shift **finding**, negative controls **pass**,
  safety/truth isolation **pass**. Completion evidence for the remaining gates is in §3.3.
- The six powered-holdout datasets were **opened and evaluated once** on 2026-12-09; the
  final holdout result is in §3.2.

## 3.2 Powered holdout result (opened and evaluated once)

The holdout was opened once on 2026-12-09 with both sign-off roles and evaluated on all six
regenerated datasets. No post-unseal config, matcher, threshold or calibration change was
made.

| Scope | Precision | Recall |
|---|---|---|
| Primary, 2027 profile A | **0.665049** (0.618932–0.708738) | **0.856250** (0.815625–0.893750) |
| Replication 2031 profile A | 0.664216 | 0.846875 |
| Replication 2032 profile A | 0.664269 | 0.865625 |
| Profile B pooled (2027/2031/2032) | **0.548293** | **0.786458** |

Primary counts: **274 TP, 0 FP, 46 FN, 138 unresolved**, 320 injection episodes and 412
eligible cases. Precision excluding unresolved is 1.0; the unresolved cases are the entire
precision gap. Design effect **1.002433** precision / **1.003135** recall; ESS **411/319**;
Brier **0.240783**; median latency 0 h, p90 1 h. `underpowered: false`.

Profile-B per-seed:

| Seed | Precision | Recall |
|---|---|---|
| 2027 | 0.538126 | 0.771875 |
| 2031 | 0.557987 | 0.796875 |
| 2032 | 0.548807 | 0.790625 |

Profile-B precision drops **11.6755 points**, exceeding the pre-registered 10-point limit and
recorded as a **finding**. Recall drops 6.979 points, within the 15-point limit.

## 3.3 Completion evidence (C1–C7)

- **Calibration Brier (C1): pass.** Calibrated Brier **0.240783** vs uncalibrated family-prior
  **0.249866** on the primary holdout cell.
- **Ablations (C2): pass.** All adaptive arms are worse than `innate_only`; mean precision
  deltas are −0.41 to −0.52 and none survives Holm (adjusted p=1.0, alpha 0.05).
- **Legitimate patterns (C2):** clean/noise-free run has **0 cases**; profile-noise run has
  **3 false-alarm cases** (published finding). Negative controls pass.
- **Variants (C2):** the frozen simulator exposes only `qty`, `zone`, `shrink_units`,
  `physical_expiry` and `observed_expiry` tags. Named held-out variants are `not_run` because
  they do not exist in the frozen simulator; no contract field was added.
- **Count efficiency (C3): fail.** Relative value gain **−33.86%** (95% bootstrap
  **−56.76% to −12.04%**) at the 1.0 equal-budget point. Per-seed gains: −12.04%, −32.78%,
  −56.76%. This is a published negative finding.
- **Learning scale (C4): finding, exploratory.** Learning-on, frozen and strong-baseline are
  identical (precision 0.694158, recall 0.841667); 266 labelled, 25 censored; learning
  holdout remains sealed and the result is calibration-only exploratory.
- **Archive/restore/rebuild (C5): pass.** Archive SHA
  `sha256:3b124ae64276113bfbadb4e4608d9947abfbcdead48f69201c457c42e7f0f8e6`;
  fresh-DB restore inserted 278 events at offsets 8723–9000. Headless rebuild over 1,560
  events matched state hash **1cbc0245…** and built 61 feature windows. Retention dry-run
  found 0 eligible rows. DLQ engine reprocess, `BOUND_EXCEEDED` and the literal
  kill-between-snapshot-and-cursor drill now pass.
- **Chaos (C6): partial finding by owner scope decision (2026-12-09).** Notification
  safety-poll fallback test passes; WMS acknowledgement loss is covered by the Phase 5
  control test; the Docker DB restart passed in the operator environment. The 50×/100× load
  drill and notification/WMS-ack Docker drills are deferred; the gate stays explicitly
  partial and is not claimed as a full pass.
- **Performance (C7): finding.** 120-day reference workload: **4,378.983 s** evaluation
  (**72.98 min**), 122,893 events, 172,801 ticks, 14.809 ms/event including ticks, 269.825 s
  generation. The 600 s target is **missed**; publish as a measured finding, not a pass.

## 4. Gate checklist

| Gate | Status here |
|---|---|
| Protocol frozen and hashed before unseal | **Pass** — pre-bind hash `84b99e43…`, current bound hash `8ba543a9…`; holdout opened once |
| Powered holdout ≥300 pooled and ≥30 per archetype, sealed and opened once | **Pass** — 6 datasets, 320 eligible each, 40/archetype; opened once with both sign-off roles and evaluated |
| No post-unseal change | **Pass** — only report/identity fixes; no protocol, threshold, matcher or calibration change |
| Deterministic campaign manifests; sequential = pool | **Pass** (phase7 tests and replay script) |
| Primary precision ≥0.80 with interval, or published failure | **Fail**: primary holdout 0.665049 (0.618932–0.708738); calibration 0.678452. Published unchanged |
| Recall gate and latency | **Pass**: primary holdout recall 0.856250 ≥ 0.75; median latency 0 h, p90 1 h |
| Safety at scale: zero unapproved writes, 100% evidence | **Pass** for the calibration and all six holdout cells |
| Count efficiency with interval | **Fail** — relative gain −33.86%, 95% −56.76% to −12.04% |
| Calibration Brier no worse than uncalibrated | **Pass** — 0.240783 vs 0.249866 |
| Design effect and ESS reported | **Pass**: calibration deff 1.0003/1.0004; primary holdout deff 1.0024/1.0031 |
| Shift drop limits | **Finding**: holdout profile-B precision drop **11.68 points** exceeds the 10-point limit; recall drop 6.98 points is within 15. Calibration shift was 10.61 points |
| Negative controls | **Pass** for the calibration campaign; no control beats the real result |
| Ablations with Holm | **Pass** — reported; no adaptive arm earns its place |
| Learning scale result; holdout status explicit | **Finding** — exploratory, learning holdout sealed |
| Equal-budget triage curve at scale | **Fail** — published negative finding |
| Stress/chaos | **Partial finding (owner deferral)** — notification fallback and WMS-ack tests pass; DB restart and kill-between-snapshot-and-cursor pass; load and Docker notification/WMS-ack drills deferred 2026-12-09, so the row is not a pass |
| Archive/restore/replay hash equality; retention dry-run | **Pass** — archive/restore/retention verified; DLQ engine reprocess, `BOUND_EXCEEDED` and kill-between-snapshot-and-cursor pass |
| Projection rebuild, incremental vs replay, two-replay equality | Rebuild hash equality **pass**; two-replay equality **pass** |
| Full reference workload ≤600 s | **Finding** — 4,378.983 s, target missed |
| Campaign manifest and `make verify-replay` | Manifest **implemented**; replay script **pass** |
| No eval/truth imports in engine; truth denied; no identifiers | Import-linter **pass**; privacy tests **4 passed**; secret scan clean; `pip-audit` no known vulnerabilities; truth grants remain as Phase 0–6 |
| `make verify-phase7`, CI and Compose | **Pass** as a single target; `immune:phase7` healthy at `0018` with API/UI/metrics probes; branch protection still to enable |
| Phase 7 report | This document |

## 5. Negative results and limitations

- The smoke run is underpowered for the Phase 7 target; it is not gate evidence.
- The **primary holdout precision gate failed**: 0.665049 < 0.80 (0.618932–0.708738).
  Calibration also failed at 0.678452. Both are published unchanged.
- The precision gap is entirely unresolved cases: 0 false positives, 138 unresolved on the
  primary holdout, precision excluding unresolved 1.0. This is a finalization/evidence-closure
  finding, not a licence to drop unresolved cases from the denominator.
- Profile-B holdout precision dropped **11.68 points**, over the pre-registered 10-point
  limit; this is a published **finding**. Recall drop 6.98 points is within 15 points.
- The primary result is from one profile-A cell (2027); replication seeds are reported
  separately and are not pooled into the primary gate.
- The detector-free control is the empty-set control, not a second detector family. It is
  reported as such.
- The random-alarm control is matched to the real alarm count and is deterministic; it is
  not a claim about chance calibration.
- Calibration Brier passes; count efficiency **fails** at −33.86% and is published.
- The reference workload **misses** the 600 s target: 4,378.983 s for 122,893 events and
  172,801 ticks on the 16-core host.
- The clean legitimate run has zero cases; the profile-noise legitimate run has 3
  false-alarm cases and is a finding.
- All adaptive ablation arms are worse than `innate_only`; none survives Holm.
- Learning-on/frozen/strong-baseline are identical; the result is exploratory because the
  learning holdout is sealed.
- The all-truth sweep still reconstructs quantity and negative-available differences only;
  the full physical/observed lot-expiry ledger remains Phase 8 work.
- The simulator is synthetic. Intervals cover simulator sampling variation, not simulator
  misspecification.
- The detection holdout was opened and evaluated once; the learning holdout remains sealed.
- The old two-day detection slice `ds-c879e431951359d8873f` remains sealed and unused.
- No dedicated learning worker was added. ADR-0030 records the decision rule and defers the
  measured decision; the current worker remains in use.
- The performance target was measured and missed: 4,378.983 s (72.98 min) for 122,893 events
  and 172,801 ticks; the 600 s target is a finding, not a pass.
- **Owner scope decision (2026-12-09):** the 50×/100× load drill and the Docker
  notification-loss/WMS-ack-loss drills are deferred. Deterministic notification-fallback
  and WMS-ack control tests remain in place. The stress/chaos gate is therefore explicitly
  **partial by scope**, not a full pass; `artifacts/reports/phase7/chaos.json` records
  `status: partial`, `reason: owner_scope_deferral`.

## 6. Reproducibility hashes

| Artifact | Hash |
|---|---|
| Phase 7 protocol (pre-bind) | `84b99e43fc51fd2429b5b37313e8754bec6bb53bb7a0ad6405c5a66da7976921` |
| Phase 7 protocol (bound `17dd1f1`) | `8ba543a9fd7c0901ffe8e9ef1889fe8470baa3f6b035c5e8e970817e1ee01cd8` |
| Earlier bound protocol (`4af5a92`, superseded) | `a2bbb17deb1a435e571748fcca09e03161ee805bc6d7fc40694702f2349f2d43` |
| Smoke campaign matrix | `3edd654d717636461a13e87f9492a9d3caae5a5a1d6500fe598417b57144db60` |
| Smoke final calibrator | `44607ceb41995816362977b87453b842d26ccd671a3c481d7af1821cb1b4ff8c` |
| Calibration baseline (`17dd1f1`) | `080e36d6973733591bc9316c27000055ce22ac31e321babfd97318ec46da0d61` |
| Calibration final calibrator (`17dd1f1`) | `a1a48b37c804bc0ac583c1afc6052c58a3f09e78fbefe6f2c557afa568a8c3ff` |
| Campaign manifest hash (calibration/self/shift) | `c9d36fbf2c785a1c903f130284ca2c8286838a69f9c0a82533ea4edb538ce288` |
| Campaign manifest hash (holdout) | `dbbb802bc07a05f604776d25eca4fc52dbe4b7acc9b236cf00b151884ddf1ce0` |
| Archive SHA | `sha256:3b124ae64276113bfbadb4e4608d9947abfbcdead48f69201c457c42e7f0f8e6` |
| Rebuild state hash | `1cbc02451f0c0468b1b5227bc565c0903a7a1288c158df795fe8fed010269acb` |

The replay script prints the manifest hash and per-cell action-log/state/score hashes for
both runs; `replay_equal=true` is the equality contract.

## 7. Remaining work

1. Phase 8 (product and pilot readiness) is planned in
   [`phase-8-product-and-pilot-readiness.md`](phase-8-product-and-pilot-readiness.md). It
   carries the published Phase 7 failures and findings unchanged.
2. The completion code, evidence and this sign-off are committed on `dev`; no push was made.
3. Deferred by owner scope decision (2026-12-09): 50×/100× load and Docker notification-loss/
   WMS-ack-loss drills. Recorded as a partial chaos finding, not a pass.
4. GitHub branch protection for `dev` is an external setting; `gh` is not available in this
   environment, so it is not verified here.

## 8. Sign-off and decision

- **Signed off:** 2026-12-09 by the project owner.
- **Gate outcome:** evaluated with published failures, not waived. Primary precision
  **0.665049** (95% CI 0.618932–0.708738) fails; count efficiency **−33.86%** (95% CI
  −56.76% to −12.04%) fails; profile-B shift **11.68 points**, learning (exploratory) and
  performance **4,378.983 s** are findings; stress/chaos is partial because the 50×/100×
  load and Docker notification/WMS-ack drills are deferred.
- **Continue/cut decision: continue.** Keep the current innate-only detection pipeline for
  Phase 8; do not add the V-detector or clonal-evolution spikes (they remain optional and
  `not_run`). Carry the primary precision gap and the count-efficiency negative result as
  remediation items. The learning and triage negative/exploratory results are published, not
  cut; the learning holdout remains sealed.
- **Evidence:** `make verify-phase7` passes as a single target; **87** DB tests, **355**
  non-DB tests, **195** unit, **29** Phase 7 and **2** chaos tests; `immune:phase7` healthy at
  `0018` with API/UI/metrics probes; `replay_equal=true`.
