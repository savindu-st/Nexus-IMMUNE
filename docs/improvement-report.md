# IMMUNE Post-Phase 8 Improvement Report

**Version 1.0** · **2026-12-12**
**Status:** Local implementation complete; B5 and external evidence remain `blocked`/`not_run`.
The plan is [`docs/improvement-implementation-plan.md`](improvement-implementation-plan.md);
governance and the decision record are in
[`docs/improvement-governance.md`](improvement-governance.md). No commit or push was made.

## 1. Baseline

| Field | Value |
|---|---|
| Phase 8 | Implemented locally; migration head `0019`; owner sign-off pending |
| Primary holdout precision | `0.665049` — fail |
| Primary holdout recall | `0.856250` — pass |
| Count efficiency | `−33.86%` — fail |
| Profile-B precision drop | `11.6755` points — finding |
| Reference workload | `4,378.983 s` — finding |
| Learning | Arms identical by construction; holdout sealed |
| External evidence | Docker, managed PITR, real-site WMS and external anchor `not_run` |

The opened detection holdout was **not** reopened. The learning holdout remains sealed.

## 2. Work-package results

| WP | Result | Evidence / note |
|---|---|---|
| P0.1–P0.3 | pass | Governance, frozen protocol `5318a2df…`, baseline snapshot |
| A1 | finding | Diagnostics implemented; demo cell classified; primary 412/274/138 blocked by missing artifacts |
| A2 | pass | Duplicate ceiling measured; no suppression enabled |
| A3 | pass | Precision bounds and metric invariants in CI |
| A4 | pass | Case-level calibration and decision curves |
| A5 | finding | FN/family tables implemented; primary 46 FN not reproducible |
| A6 | blocked | Readiness only; no new dataset/seal/unseal |
| B1 | finding | Duplicate-family policy implemented; demo has no duplicate leaks |
| B2 | finding | Gap safety passes; powered 10/30 recall not re-measured |
| B3 | finding | JSON/HTTP parity passes; full task context negative on demo |
| B4 | finding | Calibration iteration negative: dedup no effect; task context 0.636364 precision / 0.875 recall |
| B5 | blocked | New holdout not generated; A1/A5 and signed record pending |
| C1 | pass | Profiling script and baseline profile |
| C2 | pass | Event-log cursor; replay hashes unchanged |
| C3 | pass | Deadline heap; gap/recovery and exactly-once alarms |
| C4–C6 | deferred | No further optimization required for the published result; PostgreSQL batching is production-only |
| C7 | finding | 14-day budget pass at 18.067 s; 120-day reference **2,013.796 s**, 600 s target missed |
| D1 | pass | Faithful qty/probability/value/action inputs |
| D2 | pass | Equal-minute budgets, spend/unspent and ABC-only control |
| D3 | pass | Oracle/cost-sensitive portfolio, truth confined to harness |
| D4 | pass | ABC hybrid reported separately with episode de-duplication |
| D5 | fail | **−74.11%** vs ABC (95% CI −80.49% to −66.67%); production policy unchanged |
| E1 | finding | 7 false alarms / 5,541 events (1.263 per 1,000), 7 unique keys; not one duplicate |
| E2 | not_run | Robust variance floors already exist; powered shift verification belongs to E3, which is blocked |
| E3 | blocked | New profile-B holdout not authorized/generated |
| E4 | pass (invalid result) | Arms are explicitly marked degenerate; no lift is claimed |
| E5 | pass (invalid result) | Label diagnostics: 8 labels, 1 censored, no duplicate IDs; arms invalid |
| E6 | pass | Eligible-location audit frame (47 locations vs 9 detected), IPW reported |
| E7 | deferred | Candidate expansion conditional on a valid E4/E5 comparison |
| F1/F2 | not_run | Docker/Compose load and chaos drills unavailable in this environment |
| F3 | pass local / not_run external | File/stdout/webhook sinks and anchor verification tested; external WORM sink pending |
| F4 | not_run | Managed PostgreSQL/PITR instance unavailable; local backup/restore drill passes separately |
| F5 | not_run | Real-site WMS and detection-quality shadow unavailable; fake-WMS harness tested |
| F6 | deferred | Decision 3: console decision form is post-pilot; console remains read-only |
| F7 | pass | New unresolved-age, evidence-completeness, family-rate, source-lag, value/minute and DR gauges; alert rules parse |
| F8 | decided | Zero-downtime swap deferred; lot-expiry ledger NO-GO now (ADR-0037 retained) |
| G1 | partial | Local checks pass; full `make verify-improvements` includes DB/Docker and is `not_run` |
| G2 | pending | Owner sign-off required |
| G3 | pass | This report |
| G4 | recorded | Release/rollback notes below; no commit/push |

## 3. Published negative results

- **B4:** duplicate suppression does not improve the demo cell (no duplicate-family cases).
  Full task context lowers precision to `0.636364` and recall to `0.875`.
- **D5:** faithful equal-minute triage is **−74.11%** vs ABC, CI lower bound negative. The
  production policy is unchanged. Oracle and hybrid values are diagnostics, not claims.
- **E1:** seven false alarms on the injection-free legitimate scenario across profile A/B
  seeds; they are seven unique keys, not duplicates of one case.
- **E4/E5:** the learning arms are identical by construction; the report is explicitly marked
  `result_valid: false`. No learning lift is claimed.
- **C7:** the 120-day reference is still 3.36× above 600 s. It is a finding, not a pass.

## 4. Verification

Local evidence: Ruff/format clean (**304 files**); mypy **157 files**; import-linter **6/6**;
non-DB **470 passed, 96 deselected**; OpenAPI **39=39**; secret scan clean;
`replay_equal=true`; `git diff --check` clean. `make` is not installed in this shell, so the
equivalent `uv` commands were run directly. Docker/Compose, DB migrations/invariants, UI, managed
PITR, real-site WMS, external anchor and load/chaos remain **not_run** here.

## 5. Release and rollback

- **B1:** disabled by default in `configs/policy/case_identity.v1.yaml`; enabling it is a
  versioned config change and can be rolled back by setting `enabled: false` (no schema
  change, no history deletion).
- **D5:** production triage policy unchanged; the evaluation harness is additive. Rollback is
  simply using the previous evaluation/curve artifacts.
- **F3:** keep the existing file sink as the default; external sink rollout is a deployment
  config change with its own drill.
- **F7:** alert rules are additive; removing a rule is a normal deployment rollback.
- **No commit, push, tag or merge was made.** Owner sign-off (G2) is required before release.

## 6. Remaining backlog

B5 and E3 require new authorized holdouts and signed access records. F1/F2/F4/F5 require
Docker/Compose, managed PostgreSQL and a real WMS site. F6 is post-pilot by decision 3. E7 is
conditional on a valid learning comparison. C4–C6 remain performance backlog, not gates.
A1/A5 require the published campaign artifacts or a new authorized holdout.
