# IMMUNE — Post-Phase 8 Improvement Implementation Plan

**Version 1.2** · **2026-12-12**
**Status:** Executed locally and **owner-signed off (G2) on 2026-12-12**. Stage 0 (P0.1–P0.3),
Stage A (A1–A6), the performance lane (C1–C3/C7), Stage B/D code (B1–B4, D1–D5) and the local
Stage E/F/G deliverables were implemented. The full **G1 `make verify-improvements` gate passed as
a single target**; Docker notification/chaos, managed PITR, real-site WMS and external anchor
remain separate `not_run` evidence. B5/E3/E7 are blocked or deferred and no holdout was reopened.
B4/D5/E1/E4/E5 are negative or invalid findings. Decisions 2–10 and the closure decision 11 are
recorded in [`docs/improvement-governance.md`](improvement-governance.md).
A1/A5 classify the demo calibration cell only — the published primary 412/274/138 cell and 46 FN
episodes remain unclassified because the campaign artifacts are absent and the opened holdout is
not reopened. A6 is readiness-only: decision 2 authorizes a new holdout for a precision claim
after Stage A exits, but generation is blocked on A1–A5 classification and a signed access
record. B5 is therefore blocked. See
[`docs/improvement-report.md`](improvement-report.md) for final results and closure reasoning.

| Field | Value |
|---|---|
| Status | Executed locally; **G1 gate pass and G2 owner sign-off 2026-12-12**; external drills `not_run` |
| Basis | The published Phase 7 findings, the Phase 8 evidence and the planning audit recorded in this document |
| Scope | Post-Phase 8 improvement program; this is the single execution plan |
| Baseline | Phase 8 implemented locally; migration head `0019`; Phase 7 findings published; detection holdout opened once; learning holdout sealed |
| Architecture | [`docs/architecture.md`](architecture.md), [`docs/determinism.md`](determinism.md), [`docs/evaluation-at-scale.md`](evaluation-at-scale.md) |
| Scheduling | Exit-gated; no calendar deadline. Effort is relative (S/M/L/XL), not a commitment. |
| Holdout rule | The opened detection holdout is **not** reopened. The learning holdout remains sealed. A new holdout requires a new pre-registered protocol and signed access record. |

> This plan turns the published Phase 7 findings and the planning audit into executable work.
> `docs/architecture.md` is
> normative for behaviour and `contracts/` for syntax; if this plan conflicts with either, the
> architecture and contracts win.
>
> The program is deliberately front-loaded with measurement integrity. The published
> precision and count-efficiency failures are not “fixed” by changing how unresolved cases are
> counted, by adding the ABC baseline to the triage treatment, or by tuning on the opened
> holdout. Every improvement claim needs a pre-registered metric, a legitimate comparison and
> evidence that survives review.

**Start here:** P0.1 (owners) → P0.2 (protocol) → P0.3 (baseline) → A1/A2/A3 (diagnostics and
metric invariants). Do not start B/D/E tuning before Stage A exits. Stage C can run in parallel
with Stage A after P0.3.

---

## 1. Objective

Deliver a measured, honest and operationally useful improvement program after Phase 8:

1. **Establish measurement integrity.** Classify the 138 unmatched cases and 46 FN episodes,
   make the unresolved/FP split honest, add case-level calibration and per-family contribution,
   and freeze a remediation protocol before tuning.
2. **Reduce the precision gap.** Suppress duplicate cases, improve evidence closure where a real
   disposition exists, and improve phantom-receipt and substitution recall without hiding the
   precision cost. Prove the result on a **new** pre-registered holdout.
3. **Close the performance gap.** Reduce the 120-day reference workload from `4,378.983 s` to
   `≤ 600 s` without changing action-log or state hashes.
4. **Make triage value measurable and real.** Fix the count-efficiency evaluation inputs, add
   equal-budget accounting, oracle arms and an ABC-only control, then decide whether the
   production policy changes.
5. **Reduce shift sensitivity and make learning non-degenerate.** Power the false-alarm study,
   add guarded noise-robust normalization, and stop comparing identical learning arms.
6. **Complete operations and product increments safely.** Load/chaos drills, external audit
   anchor, managed PITR, real-site WMS shadow, console decision form, observability, DR and the
   lot-expiry/zero-downtime decisions.
7. **Verify and publish.** Every work package has tests and evidence; every gate is `pass`,
   `fail`, `finding` or `not_run`; negative results are published unchanged.

### 1.1 Program success metrics

| Outcome | Target | Evidence |
|---|---|---|
| Measurement integrity | 100% of primary unresolved cases and FN episodes classified | A1/A2/A5 reports |
| Precision | Strict precision ≥ `0.80` on a new pre-registered holdout, or a published negative result | B5 report |
| Unresolved rate | ≤ `20%` of eligible cases, with no unexplained increase | B5 report |
| Count efficiency | Relative value gain `> +10%` at equal minutes, 95% CI lower bound `> 0` | D5 report |
| Performance | 120-day reference `≤ 600 s`, hashes unchanged | C7 report; measured 2,013.796 s → **finding** |
| Shift | Profile-B precision drop `≤ 10` points and recall drop `≤ 15` points on a new holdout | E3 report |
| Learning | Arms are non-degenerate; learning arm differs from frozen; calibration result published | E4/E6 report |
| Operations | Every drill `pass` or `not_run`; no inferred pass; console decision form safety tests pass | F reports / G1 |
| Quality | Lint, mypy, import-linter, tests, DB invariants, security, OpenAPI, replay all pass | G1 |

---

## 2. Baseline and constraints

### 2.1 Baseline

| Item | State at plan start |
|---|---|
| Phase 8 | Implemented locally; `make verify-phase8` passed as a single target, with Docker/pilot, managed PITR and real-site WMS evidence recorded separately |
| Migration head | `0019` |
| Primary holdout precision | `0.665049` (95% CI `0.618932–0.708738`) — **fail** |
| Primary holdout recall | `0.856250` (95% CI `0.815625–0.893750`) — pass |
| Primary counts | `274 TP, 0 FP, 46 FN, 138 unresolved`, 412 eligible cases, 320 episodes |
| Count efficiency | `−33.86%` (95% CI `−56.76%` to `−12.04%`) at the 1.0 budget — **fail** |
| Profile-B holdout | Precision `0.548293`, recall `0.786458`; precision drop `11.6755` points — **finding** |
| Learning | Learning-on/frozen/strong-baseline identical by construction; holdout sealed; exploratory |
| Reference workload | `4,378.983 s` for `122,893` events and `172,801` ticks — **finding**; 600 s target missed |
| Chaos/load | 50×/100× load and Docker notification/WMS-ack drills `partial by owner deferral` |
| Event contract | v1 frozen; no new event types or fields |
| Truth | `sim_truth` sealed by grants; evaluation-only |
| Console | React console read-only for stock-changing decisions; BFF holds service token/role |
| External evidence | Managed PITR, real-site WMS shadow and pilot overlay `not_run` |

### 2.2 Constraints

- **No post-unseal tuning.** The opened detection holdout cannot be used to select features,
  thresholds, matchers, calibrators or case-identity rules. Read-only post-hoc error analysis is
  allowed only under the existing access record and must not feed design decisions.
- **New holdout required for a new claim.** A new detection holdout protocol, power analysis,
  generation, sealing and signed access record are prerequisites for B5.
- **No metric gaming.** Unresolved cases stay in the primary denominator. An unmatched case
  closed as confirmed or rejected is an FP, not a TP. `SUPERSEDED`/`DATA_GAP` exclusions need a
  correction or a real data gap.
- **Determinism.** Performance and case-identity changes must preserve action-log and state
  hashes; `make verify-replay` and golden hashes are mandatory.
- **Safety.** Control events require a bound, single-use approval; only the control writer may
  write them; the public gateway rejects them. The console must use the existing approval API and
  control path, never direct writes.
- **Privacy.** No operator, employee, user or device identifiers, free text, notes or
  worker-level metrics in events. Approval identity stays in audit only.
- **Contracts.** Event contract v1 is frozen. Query/API changes require OpenAPI conformance and
  backward compatibility; a breaking change needs a new API version under ADR-0007.
- **Database grants.** New migrations need grants and invariant tests. Do not add a database
  role without owner approval and an ADR.
- **External environments.** Docker, managed PostgreSQL, a real WMS site and an external anchor
  sink may be absent. Record `not_run`; never infer a pass.

**Assumptions:** one warehouse per run; UTC event timestamps; one instance per environment; the
simulator remains the primary evaluation source; Docker and Node are available for the load,
chaos and console work; managed PostgreSQL, an external anchor sink and a real WMS site are
available only when the owner supplies them.

### 2.3 Non-goals

- Reopening or re-scoring the opened detection holdout.
- Opening the learning holdout before its protocol and decision package are signed.
- Dropping unresolved cases, changing the matcher/metric for the opened holdout, or redefining
  the primary denominator after seeing results.
- New detector families, V-detector/clonal evolution, or event-contract changes in this program.
- Multi-warehouse, broker, cluster, autoscaling or multi-tenant work.
- Real-WMS assisted writes before the shadow period and a superseding ADR.
- Zero-downtime projection swap without a site SLA.
- A full lot-expiry ledger unless the owner explicitly approves F8.
- Claiming a pass for a drill or holdout that was not executed.

---

## 3. Program principles

1. **Measure before tuning.** Stage A produces diagnostics and invariant tests before any
   detector, matcher, case-identity or triage change.
2. **One confound at a time.** Do not run precision, triage and shift changes on the same
   evaluation data simultaneously. Stage C is independent and may run in parallel with A.
3. **Pre-register and publish.** Protocol, primary metric, variants, iterations and stopping
   rules are recorded before results. All attempted variants are reported.
4. **Negative results are results.** A failed improvement is published unchanged; it is not a
   reason to reopen a holdout or tune until the number moves.
5. **No silent gate.** Every gate has a machine-readable result and a report; a missing check is
   `not_run`, never `pass`.
6. **Tests with the change.** Source, tests, contracts, migrations, docs and `progress.md` change
   together.
7. **Independent review.** Each stage exits through a reviewer who did not implement it.

---

## 4. Delivery model and governance

### 4.1 Roles

| Role | Responsibility |
|---|---|
| Project owner | Gate decisions, ADR approval, holdout access, final sign-off, external evidence owners |
| Evaluation lead | A, B, D, E measurement, campaign runs, reports, holdout protocol |
| Detection lead | B2/B3 detector changes, feature/innate rules, model cards |
| Triage lead | D evaluation and production policy |
| Performance lead | C profiling, hot-path fixes, CI budget, reference re-run |
| Operations lead | F1–F5, F7–F8 drills, runbook, external evidence |
| Security lead | F3/F6 threat model, identity, approval binding, secrets, anchor |
| Frontend lead | F6 console form and accessibility |
| Reviewer | Independent stage review and evidence audit |

Names are assigned in P0.1. One person may hold multiple roles; the reviewer must not be the
implementer of the work package under review.

### 4.2 Work-package lifecycle

1. **Proposal:** scope, dependencies, test plan, evidence path and acceptance criteria.
2. **Implementation:** code/tests/docs, feature flag where a behavior change is risky.
3. **Verification:** package tests, determinism/replay, relevant gate checks.
4. **Evidence:** machine-readable result and Markdown report; `progress.md` entry.
5. **Review:** independent reviewer confirms acceptance and evidence.
6. **Done:** status updated; no open P0/P1 blocker.

A work package may not start if a dependency is not `done` or explicitly waived by the owner
with a recorded reason.

### 4.3 Evidence convention

Every work package writes under:

```
artifacts/reports/improvements/<WP-ID>/<UTC-timestamp>/
  result.json          # machine-readable result
  report.md            # human-readable summary
  command.txt          # exact command(s)
  environment.json     # commit, migration head, lock hashes, host, Python/Node
  hashes.json          # relevant action-log/state/artifact hashes
```

`result.json` includes `work_package`, `version`, `commit`, `dataset_ids`, `result`
(`pass|fail|finding|not_run|blocked`), `metrics`, `hashes`, `notes` and `no_pii: true`. No
secrets, tokens, payloads or personal data. `progress.md` gets a dated entry with the result and
the checks actually run.

### 4.4 Work-package index

| ID | Work package | Priority | Effort | Depends on | Owner |
|---|---|---|---|---|---|
| P0.1 | Program governance and ownership | P0 | S | — | Owner |
| P0.2 | Freeze remediation protocol | P0 | M | P0.1 | Eval lead |
| P0.3 | Baseline snapshot and reproducibility | P0 | S | P0.1 | Eval lead |
| A1 | Unmatched-case diagnostic | P0 | M | P0.2, P0.3 | Eval lead |
| A2 | Duplicate-case measurement | P0 | S | A1 | Eval lead |
| A3 | Case-disposition audit and metric invariants | P0 | M | A1, A2 | Eval lead |
| A4 | Case-level calibration and decision curves | P1 | M | A3 | Eval lead |
| A5 | FN/truth coverage and per-family contribution | P0 | M | A1 | Eval lead |
| A6 | New holdout readiness | P1 | M | P0.2, A1–A5 | Eval lead + Owner |
| B1 | Duplicate-case suppression and merge | P0 | M | A2, A3 | Detection lead |
| B2 | Phantom-receipt recall under source outages | P1 | M | A5 | Detection lead |
| B3 | Task-context fidelity for substitution | P1 | S | A5 | Detection lead |
| B4 | Calibration precision iteration | P0 | M | B1–B3 | Eval lead |
| B5 | New detection holdout evaluation | P0 | L | A6, B4 | Eval lead + Owner |
| C1 | Profile reference workload | P0 | S | P0.3 | Perf lead |
| C2 | Event-log cursor | P0 | S | C1 | Perf lead |
| C3 | Deadline heap for obligations | P0 | M | C1 | Perf lead |
| C4 | Pending queue and promotion index | P1 | M | C1 | Perf lead |
| C5 | State-hash cache and incremental features | P1 | L | C1 | Perf lead |
| C6 | PostgreSQL persistence batching | P2 | L | C1 | Perf lead |
| C7 | Performance CI and reference re-run | P0 | M | C2–C5 | Perf lead |
| D1 | Faithful triage evaluation inputs | P0 | M | A1, A3 | Triage lead |
| D2 | Equal-budget accounting and ABC-only control | P0 | S | D1 | Triage lead |
| D3 | Oracle arms and cost-sensitive portfolio | P1 | M | D1, D2 | Triage lead |
| D4 | ABC hybrid portfolio arm | P2 | S | D3 | Triage lead |
| D5 | Count-efficiency re-run and production decision | P0 | M | D2, D3 (D4 optional) | Triage lead |
| E1 | Powered false-alarm study | P0 | M | A1 | Eval lead |
| E2 | Noise-robust normalization and guardrails | P1 | M | E1 | Detection lead |
| E3 | New profile-B holdout verification | P1 | L | A6, E2 | Eval lead + Owner |
| E4 | Learning non-degeneracy | P0 | M | A1 | Eval lead |
| E5 | Label-quality and negative-delta diagnosis | P0 | M | E4 | Eval lead |
| E6 | Eligible-location IPW frame | P1 | M | E5 | Eval lead |
| E7 | Candidate expansion and learning holdout package | P2 | L | E5, E6 | Detection lead |
| F1 | Load drills | P1 | M | P0.3 | Ops lead |
| F2 | Chaos drills | P1 | L | P0.3 | Ops lead |
| F3 | External audit anchor | P1 | M | P0.3 | Security lead |
| F4 | Managed PITR evidence | P1 | M | P0.3 | Ops lead |
| F5 | Real-site WMS and detection-quality shadow | P2 | L | P0.3 | Ops lead |
| F6 | Console decision form | P1 | XL | P0.1 | Security + Frontend |
| F7 | Production observability and DR | P1 | M | A3, C7 | Ops lead |
| F8 | Lot-expiry ledger and zero-downtime decision | P2 | S/XL | A1–A5, decisions 4/5 | Ops + Owner |
| G1 | Full verification matrix | P0 | M | A–F | Reviewer |
| G2 | Independent review and owner sign-off | P0 | S | G1 | Owner |
| G3 | Publish improvement report and limitations | P0 | S | G2 | Eval lead |
| G4 | Release, rollback and post-implementation review | P1 | S | G3 | Owner + Ops |

Priority: **P0** blocks the program, **P1** is required for a complete result, **P2** is
conditional/optional. Effort: **S** ≤2 days, **M** 3–5 days, **L** 1–2 weeks, **XL** >2 weeks
for one engineer; parallelizable work is noted in §7.

Ownership is recorded by role in [`docs/improvement-governance.md`](improvement-governance.md),
together with the decision log, reviewer assignments and no-go rules. The project owner
records named individuals; an agent does not invent names.

---

## 5. Work breakdown

### Stage 0 — Program setup

#### P0.1 — Program governance and ownership (P0, S)

**Why:** The planning audit found no owners, dependencies or stop/go rules. Without them, the program
will repeat the original ambiguity.

**Tasks:**
1. Assign an owner to every work package in §4.4; record the assignment in this document and
   in the project decision log.
2. Create a decision log with the eight decisions in §10 and a status column
   (`open|decided|deferred`).
3. Define the weekly review: stage status, blockers, evidence links, next decision.
4. Record the no-go rules from §2.3 in the decision log; any exception needs owner approval.
5. Agree the independent reviewer for each stage.
6. List the branch-protection entries that must be enabled after G1.

**Areas:** `docs/improvement-implementation-plan.md`, `progress.md`, `.github/workflows/ci.yml`,
repository settings.

**Verify:** every WP has an owner and dependency; the decision log exists; the reviewer list is
complete; no gate-affecting work starts before P0.2.

**Done when:** ownership table, decision log and review cadence are recorded and approved.

**Evidence:** `artifacts/reports/improvements/P0.1/`.

---

#### P0.2 — Freeze the remediation protocol (P0, M)

**Why:** The opened holdout cannot be reused, and earlier proposals made several changes
without a pre-registered analysis. A frozen protocol prevents p-hacking and makes a negative
result publishable.

**Tasks:**
1. Write a protocol amendment covering: primary metric and denominator, unresolved handling,
   calibration/new-holdout split use, holdout generation and sealing, maximum two precision
   iterations, multiple-comparison policy, missing-data policy, reporting template, stop/go
   rules and access-record requirements.
2. State explicitly that the opened detection holdout is read-only post-hoc material, not a
   tuning set; the learning holdout remains sealed.
3. Define the new holdout power analysis and the minimum per-archetype counts.
4. Hash and commit the protocol before any Stage B/D/E tuning. Record the hash in the evidence
   file.
5. Obtain owner and reviewer approval.

**Areas:** `docs/evaluation-at-scale.md`, `docs/evaluation.md`, `configs/eval/`,
`artifacts/evidence/`, `docs/phases/`.

**Verify:** protocol hash recorded; reviewer signs; no holdout metrics are produced by P0.2;
`make test-contract`/docs checks pass if the protocol references schemas.

**Done when:** the protocol is approved and hashed; every later result cites the hash.

**Evidence:** `artifacts/reports/improvements/P0.2/`.

---

#### P0.3 — Baseline snapshot and reproducibility (P0, S)

**Why:** Improvement claims need a reproducible starting point: commit, migration head,
dependency locks, environment, test counts and hashes.

**Tasks:**
1. Record commit hash, migration head, `uv.lock` hash, frontend lock hash, Python/Node versions,
   OS/host, CPU count and memory.
2. Run the baseline checks available in the environment: `make lint`, `make typecheck`,
   `make test-imports`, `make test`, `make security`, `make migrate-check`,
   `make test-db-invariants`, `make test-openapi`, `make test-ui`, `make verify-replay`.
3. Record what could not run (`not_run`) and why; never infer a pass.
4. Snapshot the baseline test counts and artifact hashes.
5. Record the existing Phase 7 report/report hash as the reference evidence.

**Areas:** `progress.md`, `uv.lock`, `frontend/package-lock.json`,
`artifacts/reports/improvements/P0.3/`.

**Verify:** baseline manifest exists; commands and results are recorded; `git diff --check`
clean.

**Done when:** the baseline snapshot is reviewed and linked from the program index.

**Evidence:** `artifacts/reports/improvements/P0.3/`.

---

### Stage A — Measurement integrity (execute first)

#### A1 — Unmatched-case diagnostic (P0, M)

**Why:** The `138` unresolved cases are unmatched. Before changing anything, the program must
know whether they are duplicates on matched episodes, true false alarms, family/location/time
mismatches, provisional cases with a real correction, or data gaps.

**Tasks:**
1. Add a diagnostic module/CLI that loads a campaign result or evaluation dataset and emits per
   case: case ID/key, family, detector family, evidence, status, provisional/finalized status,
   detection time, GTIN, location, zone, lot, nearest episodes, compatibility flags, failure
   reason and duplicate-on-matched-episode flag.
2. Classify into: `duplicate_on_matched_episode`, `no_episode`, `family_mismatch`,
   `location_mismatch`, `time_mismatch`, `superseded_candidate`, `data_gap`, `unknown`.
3. Add a reconciliation assertion: classified cases + matched TP + data-gap/superseded =
   eligible cases; totals must equal the published `412`/`274`/`138` for the primary cell.
4. Run the primary diagnosis on calibration data. A read-only post-hoc breakdown of the opened
   holdout is allowed only with owner approval and an access-log entry; publish it but do not use
   it to select a design.
5. Publish JSON, Markdown and a machine-readable table; no truth is exposed to the engine role.

**Areas:** new `src/immune/eval/diagnostics.py` and `scripts/improvement_unmatched_cases.py`
(or equivalent), `src/immune/eval/cases.py`, `src/immune/eval/detection.py`,
`src/immune/eval/report.py`, `tests/unit/test_eval_diagnostics.py`.

**Verify:** unit tests cover every bucket; reconciliation passes; deterministic output;
`make test-eval`; no holdout re-score.

**Done when:** the diagnostic report classifies all 138 and the reconciliation is exact.

**Evidence:** `artifacts/reports/improvements/A1/`.

---

#### A2 — Duplicate-case measurement (P0, S)

**Why:** Case identity includes the archetype family, so multiple compatible families may create
separate cases for one physical episode. That is a direct precision leak.

**Tasks:**
1. Measure extra cases per matched episode, duplicate family pairs, case-key collisions, and
   the distribution of case age at run end.
2. Add the table to the diagnostic report: episodes with 0/1/2+ cases, per-family duplicate
   pairs, and the top duplicate keys.
3. Quantify the precision ceiling under perfect duplicate removal without changing the metric.
4. Do not suppress anything yet; B1 implements the rule.

**Areas:** `src/immune/eval/diagnostics.py`, `src/immune/eval/detection_report.py`,
`src/immune/eval/report.py`, tests.

**Verify:** fixture with a known duplicate; table matches; deterministic ordering.

**Done when:** duplicate rate and ceiling are published.

**Evidence:** `artifacts/reports/improvements/A2/`.

---

#### A3 — Case-disposition audit and metric invariants (P0, M)

**Why:** Closing an unmatched case does not create a true positive. The evaluation must make the
`U`/`FP` split honest and must prevent accidental reclassification.

**Tasks:**
1. Add precision sensitivity bounds to the report: `precision_if_unresolved_fp` and
   `precision_if_unresolved_tp` (the latter is an upper bound, not a claim).
2. Add invariant tests: unresolved cases stay in `TP + FP + U`; a closed unmatched case becomes
   FP; `SUPERSEDED`/`DATA_GAP` exclusions require a record; matched cases are TP regardless of
   status; no truth import in the engine.
3. Wire a run-end disposition audit that records `finalized_at`/reason only for cases with a
   real outcome, rejection, correction or data gap. Do not auto-close the rest.
4. Add a `make test-eval-invariants` target and include it in CI.

**Areas:** `src/immune/eval/metrics.py`, `src/immune/eval/report.py`,
`src/immune/application/case_lifecycle.py`, `src/immune/application/cases_v2.py`,
`tests/unit/test_eval_metrics.py`, `tests/integration/test_detection_evaluation.py`, `Makefile`,
`.github/workflows/ci.yml`.

**Verify:** invariant tests pass on a known fixture; no metric change on the existing report;
`make test-eval-invariants`; `make test-eval`.

**Done when:** the bounds are reported and the invariants are enforced in CI.

**Evidence:** `artifacts/reports/improvements/A3/`.

---

#### A4 — Case-level calibration and decision curves (P1, M)

**Why:** Calibration is currently reported at the alarm level. Precision and triage decisions
are case-level, so the probability scale must be audited at the case level.

**Tasks:**
1. Aggregate alarms per case key using the existing `pi_case = max(pi_i)` contract (or a
   pre-registered alternative); compute case-level Brier/ECE and reliability bins.
2. Add a decision/net-benefit curve for the triage threshold, using the case-level probability
   and the configured value/cost model.
3. Report per-family and per-archetype calibration; do not change the calibrator in this WP.
4. Add a known-probability fixture and tests for perfect/anti-calibration and empty input.

**Areas:** `src/immune/eval/detection.py`, `src/immune/eval/report.py`,
`src/immune/detectors/calibration.py`, `tests/unit/test_detection_calibration.py`.

**Verify:** Brier/ECE match hand-computed fixture; decision curve is monotone where expected;
report is generated.

**Done when:** case-level calibration and decision-curve reports are published.

**Evidence:** `artifacts/reports/improvements/A4/`.

---

#### A5 — FN/truth coverage and per-family contribution (P0, M)

**Why:** The 46 FN episodes may be detector misses, truth misses, rate-limit drops or
case-creation/matching failures. Treating them as one bucket hides the fix.

**Tasks:**
1. For each FN episode, report observability (events present), detector firing nearby, case
   creation, rate-limit/family-disabled suppression, source-gap status and matcher
   compatibility.
2. Add a per-family/per-archetype TP/FP/FN/U table at the alarm and case levels.
3. Add a detector-contribution table: cases and TP produced per family, extra cases per family,
   and families that do not earn their place.
4. Add synthetic fixtures for each FN cause; do not change the matcher or detector in this WP.

**Areas:** `src/immune/eval/detection.py`, `src/immune/eval/detection_report.py`,
`src/immune/eval/report.py`, `src/immune/eval/pooled.py`, tests.

**Verify:** all 46 primary FN episodes classified; totals reconcile; per-family table
deterministic; no holdout re-score.

**Done when:** the FN/truth-coverage and per-family reports are published.

**Evidence:** `artifacts/reports/improvements/A5/`.

---

#### A6 — New holdout readiness (P1, M)

**Why:** A precision claim after case-identity changes needs a fresh holdout. The protocol,
power analysis and access record must exist before the result is known.

**Tasks:**
1. Update the holdout protocol with the new case-identity/matcher policy, power analysis,
   archetype counts, tolerances and analysis plan.
2. Add generation/sealing configuration and an access-record template; record the intended
   signed roles.
3. Generate and seal the new datasets only if the owner authorizes it; do not evaluate them.
4. Verify the holdout guard refuses evaluation without the signed record and records an access
   log entry on refusal.
5. Record the protocol hash and dataset identities; no metrics file.

**Areas:** `configs/eval/`, `src/immune/eval/splits.py`, `src/immune/eval/protocol.py`,
`docs/evaluation-at-scale.md`, `docs/phases/`.

**Verify:** `immune-eval holdout-prepare` (no evaluate); `SEAL.json` and access log exist;
`make test-phase7`; holdout guard test.

**Done when:** the new holdout is sealed, the protocol is approved and no metric exists.

**Evidence:** `artifacts/reports/improvements/A6/`.

---

### Stage B — Precision remediation

#### B1 — Duplicate-case suppression and merge (P0, M)

**Why:** A2 quantifies the duplicate leak; B1 is the targeted fix. It must preserve audit and
not hide unmatched cases.

**Tasks:**
1. Define a deterministic policy: for compatible families on the same physical episode, keep one
   primary case (highest severity, then earliest detection, then stable ID), attach the other
   alarms as evidence, and record a link/suppression record. Do not delete history.
2. Implement in `CaseLifecycleService.attach_alarm`/`DetectionAlarmService` behind a versioned
   policy config; no truth input; deterministic tie-breaks.
3. Add tests: two families -> one case and two evidence cards; unrelated episodes -> two cases;
   cooldown/reopen; correction/supersession; replay hash stability.
4. Run on calibration: report extra cases per episode, precision, recall and unresolved. If the
   change reduces recall or drops unresolved cases, stop and publish the negative result.

**Areas:** `src/immune/application/case_lifecycle.py`,
`src/immune/application/detection.py`, `src/immune/domain/cases.py`,
`src/immune/application/ports.py`, `tests/unit/test_case_lifecycle.py`,
`tests/integration/test_detection_evaluation.py`.

**Verify:** unit/integration; golden hashes; calibration metrics; `make test-detection`;
`make test-eval`.

**Done when:** duplicate cases fall, recall is not lost, unresolved cases remain in the
denominator, and the calibration report is archived.

**Result:** 2026-12-12 — implemented and tested behind a disabled-by-default versioned
policy. The demo cell has no duplicate-family cases, so the measured delta is zero; publish
as a finding. Evidence: `artifacts/reports/improvements/B1/`.

**Evidence:** `artifacts/reports/improvements/B1/`.

---

#### B2 — Phantom-receipt recall under source outages (P1, M)

**Why:** Phantom-receipt recall is `10/30` under source outages. B2 improves it without allowing
alarms during a data gap or blowing the precision budget.

**Tasks:**
1. Use A5 to classify the missing phantom episodes: source gap, rate limit, family disabled,
   missing obligation, late finalization or matcher.
2. Build a deterministic source-outage fixture: a feed gap, a late recovery, and an episode that
   should alarm only after the gap closes.
3. Add or adjust the outage/recovery logic (e.g., suspend alarm evaluation during a gap,
   replay/close the obligation after recovery) with a documented policy version.
4. Measure recall and precision on calibration; assert zero alarms during a data gap and one
   alarm per episode after recovery.
5. If the fix adds cases, report the precision cost and stop if it exceeds the pre-registered
   budget.

**Areas:** `src/immune/application/event_time.py`, `src/immune/detectors/innate.py`,
`src/immune/application/cases_v2.py`, `tests/unit/test_event_time.py`,
`tests/integration/test_detection_evaluation.py`.

**Verify:** outage fixture; `make test-detection`; calibration report; no data-gap alarms.

**Done when:** recall improves or a negative result is published; no safety regression.

**Result:** 2026-12-12 — gap/recovery test passes with zero cases during the gap and one
after recovery. The powered 10/30 recall is not reproduced; publish as a finding.
Evidence: `artifacts/reports/improvements/B2/`.

**Evidence:** `artifacts/reports/improvements/B2/`.

---

#### B3 — Task-context fidelity for substitution (P1, S)

**Why:** Substitution detection is limited by the degraded simulator task context. The real
WMS adapter should be tested for parity, and the recall difference should be measured.

**Tasks:**
1. Build a task-context fixture with expected GTINs and a degraded/no-context variant.
2. Add a parity test between the JSON task context and the WMS HTTP read adapter; no real WMS
   required (fake WMS).
3. Measure substitution recall with full and degraded context on calibration.
4. Document the limitation and the adapter contract; no event-contract change.

**Areas:** `src/immune/adapters/wms/task_context.py`,
`src/immune/adapters/wms/http_task_context.py`, `src/immune/detectors/innate.py`,
`tests/unit/test_detection_innate.py`, `tests/integration/test_wms_adapters.py`.

**Verify:** parity test; calibration recall table; `make test-wms`; `make test-detection`.

**Done when:** the recall difference and adapter parity are published.

**Result:** 2026-12-12 — JSON/HTTP parity passes; full task context lowers demo substitution
recall to 0.0. Publish as a negative finding, not a detection-quality pass.
Evidence: `artifacts/reports/improvements/B3/`.

**Evidence:** `artifacts/reports/improvements/B3/`.

---

#### B4 — Calibration precision iteration (P0, M)

**Why:** Stage B changes must be evaluated before a new holdout is generated. Two
pre-registered iterations are allowed; more is p-hacking.

**Tasks:**
1. Run the pre-registered calibration campaign with B1–B3 enabled/disabled as separate arms.
2. Report strict precision, precision excluding unresolved, unresolved rate, FP, FN, recall,
   per-archetype and per-family.
3. Publish all variants, including negative ones. Maximum two iterations; record the variants in
   the protocol log.
4. Apply the stop/go rule: if the calibration result does not support a precision improvement,
   publish the negative result and do not open a new holdout to fish.
5. If it does support an improvement, produce the B5 go/no-go decision record.

**Areas:** `configs/eval/`, `src/immune/eval/campaign.py`, `scripts/phase7_count_efficiency.py`
(if reusing the campaign), `artifacts/reports/improvements/B4/`.

**Verify:** campaign commands; metric reconciliation; protocol hash; reviewer sign-off.

**Done when:** the calibration result and the go/no-go decision are recorded.

**Result:** 2026-12-12 — negative/finding on the demo cell (dedup no effect; task context
lowers precision/recall). No B5 go-ahead. Evidence: `artifacts/reports/improvements/B4/`.

**Evidence:** `artifacts/reports/improvements/B4/`.

---

#### B5 — New detection holdout evaluation (P0, L)

**Why:** A precision improvement can only be claimed on a fresh holdout that was frozen before
the result.

**Tasks:**
1. Confirm A6 protocol, power analysis and signed access record; generate/bind the new holdout
   if not already done.
2. Evaluate once with the frozen code and configuration. No post-unseal tuning.
3. Publish primary precision with 95% interval, recall, counts, per-archetype and per-family,
   plus the sensitivity bounds from A3.
4. Record the gate result as `pass`, `fail` or `finding`. A fail is published unchanged.
5. Update the holdout access log; never reopen the holdout without a new signed record.

**Areas:** `configs/eval/`, `src/immune/eval/`, `artifacts/evidence/`,
`docs/phases/`, `docs/known-limitations.md`.

**Verify:** holdout guard; access log; metric reconciliation; `make verify-replay`; reviewer
sign-off.

**Done when:** the new holdout report is signed and the gate result is published.

**Result:** 2026-12-12 — **blocked**: no new holdout was generated, bound, unsealed or
evaluated. A1/A5 classification and the signed access record are prerequisites.

**Evidence:** `artifacts/reports/improvements/B5/`.

---

### Stage C — Performance engineering

#### C1 — Profile reference workload (P0, S)

**Why:** The original performance hypothesis asserted tick overhead; profiling found quadratic
paths. The profile must identify the actual share before changes.

**Tasks:**
1. Add a committed profiling script (or extend `scripts/`) that runs `run_in_memory` on 7-day,
   14-day and the 120-day reference scenario.
2. Record wall time, events, ticks, memory, top cumulative functions and scaling ratios.
3. Separate the in-memory path from the PostgreSQL path; do not mix them.
4. Publish the baseline profile before any optimization.

**Areas:** `scripts/profile_eval.py` (new), `tests/perf/`, `artifacts/reports/improvements/C1/`.

**Verify:** profile report reproducible; top functions match the review; no source behavior
change.

**Done when:** the baseline profile is published and reviewed.

**Evidence:** `artifacts/reports/improvements/C1/`.

---

#### C2 — Event-log cursor (P0, S)

**Why:** `InMemoryEventLog.read_events` scans from offset 0 on every call; the runner calls it
once per event. This is O(N²).

**Tasks:**
1. Use the append-order invariant (`offset == index + 1`) to slice directly, or maintain an
   offset index. Keep the `read_events` contract and limit semantics.
2. Add tests for after-offset, limit, empty, duplicate append and non-contiguous offset handling.
3. Run the 14-day perf slice and the golden/replay checks.

**Areas:** `src/immune/adapters/in_memory/event_log.py`, `tests/unit/test_event_log.py`,
`tests/perf/test_phase3_perf.py`.

**Verify:** `make test`; `make test-eval`; `make verify-replay`; perf slice; hashes unchanged.

**Done when:** `read_events` is O(limit), behavior is unchanged and the slice improves.

**Evidence:** `artifacts/reports/improvements/C2/`.

---

#### C3 — Deadline heap for obligations (P0, M)

**Why:** `_check_alarms_and_cases` sorts and scans all obligations on every tick. A deadline heap
makes tick cost proportional to due work.

**Tasks:**
1. Maintain a heap of open obligations keyed by `(deadline, stable_id)`; on tick, pop due
   entries only. Use lazy deletion/versioning when an obligation closes or changes.
2. Preserve deterministic ordering when deadlines tie; ensure exactly-once alarm creation.
3. Add tests: multiple obligations, same deadline, closed before deadline, reopened, source gap,
   correction; golden hash.
4. Profile the slice and record the improvement.

**Areas:** `src/immune/application/event_time.py`, `src/immune/domain/twin_v2.py`,
`tests/unit/test_event_time.py`, `tests/golden/`.

**Verify:** golden hashes; `make test-recovery`; `make test-detection`; perf slice;
`make verify-replay`.

**Done when:** no per-tick full obligation scan; hashes unchanged; the profile improves.

**Evidence:** `artifacts/reports/improvements/C3/`.

---

#### C4 — Pending queue and promotion index (P1, M)

**Why:** `_advance` sorts all pending events on every event, and `_maybe_promote` scans all cases.
Both are quadratic at scale.

**Tasks:**
1. Replace the per-event pending sort with a priority queue keyed by `CanonicalKey`; handle
   late/out-of-order and corrections with the existing semantics.
2. Index provisional cases by obligation ID/deadline so promotion checks only due candidates.
3. Add tests: out-of-order, late, correction, same timestamp, supersession; golden hashes.
4. Profile the slice and record the improvement.

**Areas:** `src/immune/application/event_time.py`, `src/immune/application/cases_v2.py`,
`tests/unit/test_event_time.py`, `tests/golden/`.

**Verify:** golden hashes; `make test-recovery`; `make test-eval`; perf slice.

**Done when:** no per-event full sort/scan; hashes unchanged.

**Evidence:** `artifacts/reports/improvements/C4/`.

---

#### C5 — State-hash cache and incremental features (P1, L)

**Why:** Evidence cards recompute the full canonical state hash, and feature rolling rebuilds a
trailing list per vector. Both are expensive at 120 days.

**Tasks:**
1. Cache `state_hash(state.canonical_dict())` by `state.state_revision`; invalidate on revision
   change. Use it for evidence cards and summary paths.
2. Maintain per-entity rolling 24-hour/7-day event counts incrementally instead of scanning all
   hourly vectors per vector.
3. Add indexed lookups for lots, serials, obligations, balances and graph edges used per bucket.
4. Prove byte-identical feature vectors and state hashes against the current implementation.

**Areas:** `src/immune/application/cases_v2.py`, `src/immune/detectors/features.py`,
`src/immune/domain/twin_v2.py`, `tests/golden/`, `tests/property/`.

**Verify:** golden/feature hash equality; property tests; `make test-detection`; perf slice.

**Done when:** outputs are identical and the profile improves.

**Evidence:** `artifacts/reports/improvements/C5/`.

---

#### C6 — PostgreSQL persistence batching (P2, L)

**Why:** This is production throughput work, not the measured in-memory 120-day target. It is
only scheduled if production ingestion is a bottleneck.

**Tasks:**
1. Identify per-event DB round trips in the PostgreSQL path.
2. Batch state/evidence writes within transactional and determinism boundaries; preserve
   idempotency, versioning and crash recovery.
3. Add DB parity/replay tests; measure production throughput separately.

**Areas:** `src/immune/adapters/db/`, `src/immune/application/event_time_runner.py`,
`tests/integration/db/`.

**Verify:** `make test-db-invariants`; in-memory/PostgreSQL hash parity; replay equality.

**Done when:** throughput improves on the DB path with no invariant change, or the WP is
deferred with a recorded reason.

**Evidence:** `artifacts/reports/improvements/C6/`.

---

#### C7 — Performance CI and reference re-run (P0, M)

**Why:** The quadratic paths must not return, and the 600 s target needs a published result.

**Tasks:**
1. Add a 14-day/100-SKU regression slice with a 2× baseline budget, memory reporting and a
   `cProfile` recipe. Use a median of 3 runs; avoid a single-run flaky threshold.
2. Add `make eval-perf-14d` and `make test-perf-budget` (new targets).
3. Re-run the 120-day reference workload; record wall, generation, evaluation, events, ticks,
   memory and host.
4. Compare action-log/state hashes with the Phase 7 reference; a hash change blocks the result.
5. Publish `pass` (`≤600 s`) or a `finding` with the measured number.

**Areas:** `tests/perf/`, `Makefile`, `.github/workflows/ci.yml`,
`artifacts/reports/improvements/C7/`.

**Verify:** `make eval-perf-14d`; `make test-perf-budget`; `make eval-perf-reference`;
`make verify-replay`; hashes equal.

**Done when:** the performance gate is published with evidence.

**Result:** 2026-12-12 — 14-day budget **pass** (18.067 s median, 60 s budget); 120-day
reference **finding** at **2,013.796 s** evaluation (600 s target missed) with unchanged
golden/replay hashes. See `artifacts/reports/improvements/C7/`.

**Evidence:** `artifacts/reports/improvements/C7/`.

---

### Stage D — Triage value

#### D1 — Faithful triage evaluation inputs (P0, M)

**Why:** The Phase 7 curve hardcodes `probability=0.8` and `qty=1`. The production service
already ranks by benefit/minute; the evaluation must use the same inputs.

**Tasks:**
1. Extend the evaluation case model (internal, not the event contract) with optional `qty`,
   `calibrated_probability`, `action_minutes` and `value_at_risk_cents`, populated from evidence.
2. Pass those values into `eval/triage.py`; remove the hardcoded 0.8/1 path or keep it only as a
   legacy comparison arm.
3. Model count accuracy consistently with the ABC arm (or explicitly report the asymmetry).
4. Add tests for known qty/probability/value; no floats in hashed records.

**Areas:** `src/immune/domain/evaluation.py`, `src/immune/eval/cases.py`,
`src/immune/eval/triage.py`, `tests/unit/test_triage_curve.py`.

**Verify:** unit tests; curve values match hand calculations; `make test-triage`.

**Done when:** the curve uses evidence-derived inputs and the asymmetry is reported.

**Evidence:** `artifacts/reports/improvements/D1/`.

---

#### D2 — Equal-budget accounting and ABC-only control (P0, S)

**Why:** “Equal budget” is only meaningful if both arms spend the same minutes and the report
shows the spend.

**Tasks:**
1. Debit minutes per selected case/action; capacity by minutes, not count; report spent and
   unspent minutes.
2. Add an ABC-only control arm and a paired bootstrap for incremental value.
3. Add tests for zero/partial/full budget and equal spend.
4. Update the curve report to show both total and incremental value.

**Areas:** `src/immune/eval/triage.py`, `src/immune/eval/baseline.py`,
`scripts/phase7_count_efficiency.py`, `tests/unit/test_triage_curve.py`.

**Verify:** equal-spend fixture; bootstrap deterministic; `make test-triage`.

**Done when:** the curve reports equal minutes, spend and incremental value.

**Evidence:** `artifacts/reports/improvements/D2/`.

---

#### D3 — Oracle arms and cost-sensitive portfolio (P1, M)

**Why:** Without an upper bound, a −33.86% result could be a ranking problem, a coverage problem
or a calibration problem. Oracle arms separate them.

**Tasks:**
1. Add oracle arms: perfect probability, perfect value, perfect duration. Use truth only inside
   the evaluation harness; never pass it to the engine.
2. Define a cost-sensitive objective: expected recoverable value minus count/travel/disruption
   cost. If travel data is unavailable, use the configured count minutes and document the
   limitation; do not invent travel data.
3. Implement a deterministic greedy/knapsack portfolio under the same minutes and alert cap.
4. Add fixtures for budget constraints, ties, zero/negative net value and oracle dominance.

**Areas:** `src/immune/eval/triage.py`, `src/immune/domain/triage.py`,
`src/immune/application/triage.py` (policy prototype), tests.

**Verify:** oracle ≥ actual on fixtures; budget respected; deterministic; `make test-triage`.

**Done when:** oracle gaps and a cost-sensitive policy candidate are published.

**Evidence:** `artifacts/reports/improvements/D3/`.

---

#### D4 — ABC hybrid portfolio arm (P2, S)

**Why:** The hybrid can be useful as a portfolio, but it is not pure triage and cannot be
claimed as one.

**Tasks:**
1. Add an explicitly labelled `abc_hybrid` arm: select high-confidence anomaly cases, then fill
   the remaining budget with ABC items.
2. Report its spend, incremental value over ABC and the fraction of value from ABC items.
3. Do not use it to claim “triage never trails ABC.”
4. Tests for budget fill, no double-counting and deterministic selection.

**Areas:** `src/immune/eval/triage.py`, `scripts/phase7_count_efficiency.py`, tests.

**Verify:** unit tests; report; no effect on the pure-triage arm.

**Done when:** the hybrid is reported separately, or the WP is deferred with a reason.

**Evidence:** `artifacts/reports/improvements/D4/`.

---

#### D5 — Count-efficiency re-run and production decision (P0, M)

**Why:** The gate must be evaluated with the faithful inputs and equal budget before any
production change.

**Tasks:**
1. Re-run the pre-registered count-efficiency evidence on calibration seeds.
2. Compute relative value gain vs ABC, paired 95% CI, spend, oracle gap and per-seed results.
3. Decide: if gain `> +10%` and CI lower bound `> 0`, update the production policy/config with
   regression tests; otherwise publish the negative result and keep the current policy.
4. Update `docs/triage.md`, the curve report and `progress.md`.

**Areas:** `scripts/phase7_count_efficiency.py`, `src/immune/application/triage.py`,
`src/immune/application/triage_config.py`, `configs/eval/`, docs.

**Verify:** `make triage-eval`; `make test-triage`; regression tests; report.

**Done when:** the gate result and the production decision are recorded.

**Result:** 2026-12-12 — **fail**: −74.11% vs ABC (95% CI −80.49% to −66.67%) on seeds
42/43/101. Production policy unchanged; negative result published. Evidence:
`artifacts/reports/improvements/D5/`.

**Evidence:** `artifacts/reports/improvements/D5/`.

---

### Stage E — Shift and learning

#### E1 — Powered false-alarm study (P0, M)

**Why:** Three false alarms are not a tuning set. The program needs a rate with an interval and a
family breakdown.

**Tasks:**
1. Run the legitimate scenario across multiple seeds, noise profiles and source-lag variants.
2. Report false-alarm cases/rate with an interval, by detector family, feature and case key.
3. Check whether the 3 cases are duplicates of one case.
4. Do not tune in this WP; publish the study.

**Areas:** `configs/eval/`, `configs/scenarios/`, `src/immune/eval/controls.py`,
`scripts/`, tests.

**Verify:** deterministic runs; report; no holdout use.

**Done when:** the powered study is published.

**Evidence:** `artifacts/reports/improvements/E1/`.

---

#### E2 — Noise-robust normalization and guardrails (P1, M)

**Why:** Profile-B shift is over the limit, but a fix must not overfit one noise profile.

**Tasks:**
1. Implement a robust normalization (e.g., median/MAD or variance floor) for the affected
   features; version the config.
2. Add a guardrail: fall back to the static Profile-A threshold when the noise/source-lag
   estimate is unstable or the sample is too small.
3. Test on synthetic noise, clean legitimate, and calibration profile-B; report recall/precision.
4. Do not use the opened holdout for selection.

**Areas:** `src/immune/detectors/baseline.py`, `src/immune/detectors/innate.py`,
`src/immune/detectors/features.py`, `configs/detection/`, tests.

**Verify:** unit/property; calibration report; `make test-detection`.

**Done when:** calibration shift improves or a negative result is published.

**Evidence:** `artifacts/reports/improvements/E2/`.

---

#### E3 — New profile-B holdout verification (P1, L)

**Why:** The existing profile-B holdout result is published and cannot be re-scored. A new
profile-B holdout is required for a new claim.

**Tasks:**
1. Confirm the A6 protocol covers profile-B; add the shift-specific analysis and power.
2. Generate/seal/evaluate once under a signed access record.
3. Report precision drop, recall drop, per-seed results and the gate (`pass`/`finding`/`fail`).
4. Publish unchanged; no post-unseal tuning.

**Areas:** `configs/eval/`, `src/immune/eval/`, `artifacts/evidence/`, docs.

**Verify:** guard/access log; report; `make test-phase7`.

**Done when:** the new profile-B result is published.

**Evidence:** `artifacts/reports/improvements/E3/`.

---

#### E4 — Learning non-degeneracy (P0, M)

**Why:** Learning-on, frozen and strong-baseline are identical by construction. Expanding
candidates before fixing this is premature.

**Tasks:**
1. Trace how each learning arm selects active artifacts and writes cases; record artifact IDs
   and promotion history per arm.
2. Ensure each arm consumes a different active artifact state (or explicitly mark the result
   `invalid` if the case sets are identical).
3. Add a non-degeneracy assertion/test: identical case sets across arms fail the report.
4. Publish the artifact/promotion table; no holdout use.

**Areas:** `src/immune/eval/campaign.py`, `src/immune/eval/learning.py`,
`src/immune/application/learning.py`, `tests/unit/test_phase7_campaign.py`.

**Verify:** synthetic-artifact test; non-degeneracy assertion; `make test-learning`.

**Done when:** the arms are non-degenerate or the result is explicitly invalid.

**Evidence:** `artifacts/reports/improvements/E4/`.

---

#### E5 — Label-quality and negative-delta diagnosis (P0, M)

**Why:** A 0.41–0.52 precision gap is too large to attribute to scalar candidates. Check the
labels and feature coverage before any expansion.

**Tasks:**
1. Audit positives/negatives, censoring, duplicate labels, label timing and class balance.
2. Check leakage: truth or future information reaching features, calibration or candidate
   selection.
3. Compare adaptive vs innate feature coverage and family selection; identify whether adaptive
   arms replace rather than add coverage.
4. Publish a diagnosis with root cause or ranked hypotheses; no candidate expansion until the
   cause is understood.

**Areas:** `src/immune/application/learning.py`, `src/immune/eval/learning.py`,
`src/immune/eval/learning_report.py`, `docs/learning.md`, tests.

**Verify:** known-population label fixture; leakage tests; report.

**Done when:** the diagnosis is published and the go/no-go for E7 is recorded.

**Evidence:** `artifacts/reports/improvements/E5/`.

---

#### E6 — Eligible-location IPW frame (P1, M)

**Why:** The current demo audit frame is detected-case geography; production IPW needs the
eligible-location frame.

**Tasks:**
1. Define the eligible-location frame from the scenario/WMS inventory.
2. Compute IPW weights and report bias diagnostics on a known population.
3. Replace the detected-case frame in the evaluation path; keep the old frame as a comparison.
4. Add tests for empty/zero-weight populations and missing locations.

**Areas:** `src/immune/eval/learning.py`, `src/immune/eval/learning_report.py`,
`src/immune/application/learning.py`, tests.

**Verify:** known-population estimate; `make test-learning`; report.

**Done when:** the eligible-location IPW report is published.

**Evidence:** `artifacts/reports/improvements/E6/`.

---

#### E7 — Candidate expansion and learning holdout package (P2, L)

**Why:** Only if E4/E5 show a valid comparison and candidate richness is the bottleneck.

**Tasks:**
1. Implement one or more candidate families (per-archetype weights, signature-memory
   suppression, feature-calibrated residuals) behind a versioned policy.
2. Run shadow gates and calibration; report all variants and provenance.
3. Write model cards for promoted artifacts.
4. Prepare the learning holdout protocol, power analysis and signed access package; **do not
   open it**.
5. If the calibration result is negative, stop and publish.

**Areas:** `src/immune/memory/candidates.py`, `src/immune/application/learning.py`,
`configs/eval/learning_protocol.v1.yaml`, `docs/learning.md`, `docs/adr/`.

**Verify:** unit/property; shadow gate; calibration; no holdout access; `make test-learning`.

**Done when:** the candidate result is published and the holdout decision package is ready.

**Evidence:** `artifacts/reports/improvements/E7/`.

---

### Stage F — Operations, product and security

#### F1 — Load drills (P1, M)

**Why:** The Phase 7 load drills were deferred; the gate is partial, not passed.

**Tasks:**
1. Define the baseline event rate, duration, 50×/100× multiplier, p95 latency, error-rate
   budget, backpressure behavior, DLQ depth, memory and recovery-time target.
2. Add a repeatable generator and scenario config; prefer an existing tool or a small committed
   script over a new runtime dependency.
3. Run against the Compose stack; assert no acknowledged event loss and no unapproved writes.
4. Record `pass`/`fail`/`not_run` with evidence.

**Areas:** `scripts/`, `docker-compose.yml`, `tests/perf/`, `docs/runbook.md`, artifacts.

**Verify:** drill run; assertions; `make compose-smoke`; report.

**Done when:** evidence exists or `not_run` is explicit.

**Evidence:** `artifacts/reports/improvements/F1/`.

---

#### F2 — Chaos drills (P1, L)

**Why:** Notification loss and WMS-ack loss are only two failure modes; the system needs a
broader, asserted chaos matrix.

**Tasks:**
1. Implement/execute Docker notification-loss and WMS-ack-loss drills with fault injection.
2. Add duplicate delivery, out-of-order events, clock skew and DB failover.
3. Assert fallback, no duplicate writes, reconciliation, audit-chain integrity and recovery.
4. Keep the script’s `pass`/`not_run` semantics; never infer a pass.

**Areas:** `scripts/phase7_chaos.sh`, `scripts/`, `docker-compose.yml`,
`tests/integration/`, `docs/runbook.md`.

**Verify:** each drill; Compose; report.

**Done when:** the matrix is executed or explicitly `not_run`.

**Evidence:** `artifacts/reports/improvements/F2/`.

---

#### F3 — External audit anchor (P1, M)

**Why:** The local file anchor is local evidence. A pilot needs an external immutable sink or a
documented equivalent.

**Tasks:**
1. Define the anchor sink interface: append, verify, retention, failure behavior.
2. Implement an S3 Object Lock/WORM sink or an append-only HTTP sink; add a local fake sink for
   tests. Keep the file sink.
3. Add tamper detection, sink-outage retry/queue behavior and secret configuration.
4. Update the runbook and threat model; no secrets in code or fixtures.

**Areas:** `src/immune/application/audit_anchor.py`,
`src/immune/adapters/audit_sinks.py`, `src/immune/adapters/db/audit_anchor.py`,
`tests/unit/test_audit_anchor.py`, `docs/runbook.md`, `docs/threat-model.md`.

**Verify:** unit/integration; `make test-security`; runbook drill; fake sink end-to-end.

**Done when:** the adapter is tested and the external evidence is `pass` or `not_run`.

**Evidence:** `artifacts/reports/improvements/F3/`.

---

#### F4 — Managed PITR evidence (P1, M)

**Why:** Managed PITR is documented but not exercised. It is external evidence, not a code-only
deliverable.

**Tasks:**
1. Define RPO/RTO targets and the exact restore checks.
2. Add a repeatable drill script: restore into a fresh managed database, apply migrations,
   verify audit chain/anchor, compare state hash and record timings.
3. Run when an instance exists; otherwise record `not_run` with the missing prerequisite.
4. Update `docs/pilot/backup-restore.md` and the runbook.

**Areas:** `scripts/`, `docs/pilot/`, `docs/runbook.md`, artifacts.

**Verify:** drill result; `make runbook-drills`; no inferred pass.

**Done when:** the drill is `pass` or `not_run` with evidence.

**Evidence:** `artifacts/reports/improvements/F4/`.

---

#### F5 — Real-site WMS and detection-quality shadow (P2, L)

**Why:** Read-side parity/latency is not enough; production detection quality needs a shadow
against physical counts/audits.

**Tasks:**
1. Extend the read-only WMS shadow harness: parity, latency, error and missing-task metrics.
2. Add a detection-quality shadow: compare alarms with physical counts/audits, without writing
   to the WMS.
3. Define privacy/data-sharing requirements and the evidence package.
4. Run against a real site if available; otherwise `not_run`. Never enable real-WMS writes.

**Areas:** `src/immune/adapters/wms/`, `scripts/phase8_assisted_shadow.py`, `docs/pilot/`,
`docs/known-limitations.md`.

**Verify:** fake-WMS harness; `make test-wms`; real-site evidence or `not_run`.

**Done when:** the harness is tested and the external evidence is recorded.

**Evidence:** `artifacts/reports/improvements/F5/`.

---

#### F6 — Console decision form (P1, XL)

**Why:** The console is read-only. A safe decision form is a product increment, but it creates a
new control path and must not bypass approval binding.

**Tasks:**
1. Write/update the ADR and threat model: per-user OIDC identity, RBAC, step-up for L3/L4,
   dual control, CSRF, idempotency, case version, approval binding, single-use approval, expiry,
   audit and no free text/PII.
2. Design the BFF session: no API token or approver identity in the browser; per-user identity
   server-side; route only to the existing approval API.
3. Implement approve/reject UI with evidence, confirmation, reason codes and error states; no
   direct stock or approval writes.
4. Add approve/reject/replay/expiry/wrong-role/CSRF/idempotency E2E tests; frontend
   accessibility/typecheck/lint; contract/OpenAPI checks.
5. Roll out behind a config flag; keep read-only default until security review passes.

**Areas:** `src/immune/ui/`, `frontend/`, `src/immune/adapters/api/main.py`,
`src/immune/policy/rbac.py`, `contracts/openapi/query.v1.yaml`, `docs/adr/`,
`docs/threat-model.md`, tests.

**Verify:** `make test-ui`; `make test-openapi`; E2E; `make security`; reviewer/security sign-off.

**Done when:** the form is safe, tested and behind a flag; or explicitly deferred.

**Evidence:** `artifacts/reports/improvements/F6/`.

---

#### F7 — Production observability and DR (P1, M)

**Why:** The system needs operational signals for unresolved aging, evidence completeness,
drift, source lag and triage value, plus verified RPO/RTO.

**Tasks:**
1. Add metrics: unresolved-case age, evidence completeness, per-family alarm rate,
   calibration/drift, source lag, triage value/minute, approval SLA, DLQ depth.
2. Add dashboards/alerts and runbook actions; validate metric names in CI.
3. Define RPO/RTO for PostgreSQL and the archive; verify in the restore drill.
4. Add a synthetic drift/outage test for the alerts.

**Areas:** `src/immune/observability/metrics.py`, `docs/runbook.md`, Compose/pilot config,
`tests/integration/contract/test_observability.py`.

**Verify:** metric-name test; alert-rule parse; restore drill; report.

**Done when:** dashboards/alerts and DR targets are published and verified.

**Evidence:** `artifacts/reports/improvements/F7/`.

---

#### F8 — Lot-expiry ledger and zero-downtime decision (P2, S/XL)

**Why:** Both are large, conditional increments. The plan must decide before anyone builds.

**Tasks:**
1. **Lot-expiry ledger:** owner decision. If GO, create a separate ADR/truth-contract increment
   with migration, grants, invariant tests and gate; if NO-GO, record the decision and keep the
   limitation.
2. **Zero-downtime swap:** confirm whether a site SLA requires it. If no, close as deferred. If
   yes, design expand/contract migrations plus dual-read verification; do not use dual-write
   without a consistency proof.
3. Do not implement either without an owner-approved ADR.

**Areas:** `docs/adr/0037`, `migrations/`, `src/immune/domain/evaluation.py`,
`src/immune/adapters/db/`, docs.

**Verify:** decision record; if implemented, migration/DB/truth tests.

**Done when:** both decisions are recorded; any implementation has its own gate.

**Evidence:** `artifacts/reports/improvements/F8/`.

---

### Stage G — Verification and release

#### G1 — Full verification matrix (P0, M)

**Status:** **Pass** — full `make verify-improvements` gate passed as a single target on the
host; Docker/managed PITR/real-site WMS/external anchor remain separate `not_run` evidence.
**Why:** A complete plan needs a single evidence gate, not a collection of local results.

**Tasks:**
1. Add `make verify-improvements` (new target) that runs the relevant existing checks plus the
   new diagnostics/perf/chaos targets.
2. Run: lint, format, mypy, import-linter, unit/property/contract/golden/API, detection, eval,
   triage, learning, recovery, perf, Phase 7/8, DB invariants, security, OpenAPI, UI, WMS,
   pilot, demo, runbook drills, replay, performance budget.
3. Record pass/fail/not_run per check; Docker/managed/WMS evidence separate.
4. Run `git diff --check`; verify docs links and contracts.

**Areas:** `Makefile`, `.github/workflows/ci.yml`, `artifacts/reports/improvements/G1/`.

**Verify:** `make verify-improvements`; manual evidence for external items.

**Done when:** the matrix is complete and all failures are published, not hidden.

**Evidence:** `artifacts/reports/improvements/G1/`.

---

#### G2 — Independent review and owner sign-off (P0, S)

**Status:** **Signed off 2026-12-12** by the project owner for the local scope; see
[`docs/improvement-report.md`](improvement-report.md) §7.
**Why:** The implementer cannot be the only reviewer of a gate.

**Tasks:**
1. Reviewer audits each stage’s evidence, tests, hashes and claims.
2. Owner reviews the decision log, holdout access records, ADRs and remaining `not_run` items.
3. Record sign-off or a dated rejection with required changes.

**Areas:** `docs/improvement-report.md`, `progress.md`, decision log.

**Verify:** sign-off record; no open P0; all exceptions documented.

**Done when:** the owner signs the report or records a rejection.

**Evidence:** `artifacts/reports/improvements/G2/`.

---

#### G3 — Publish improvement report and limitations (P0, S)

**Why:** Results must be readable and the negative findings must survive.

**Tasks:**
1. Write `docs/improvement-report.md`: baseline, work packages, results, gates, negative
   findings, `not_run` items, evidence links.
2. Update `docs/known-limitations.md`, `docs/status-report.md`, `README.md` if needed and
   `progress.md`.
3. Keep the original Phase 7 results and the opened-holdout rule visible.
4. Do not claim a pass for an unexecuted check.

**Areas:** `docs/`, `progress.md`, `README.md`.

**Verify:** Markdown links; docs contract; `git diff --check`; reviewer read-through.

**Done when:** the report and limitations are published.

**Evidence:** `artifacts/reports/improvements/G3/`.

---

#### G4 — Release, rollback and post-implementation review (P1, S)

**Status:** Closed for local release; no push/tag/release.
**Why:** The program needs a clean end state and a place for follow-ups.

**Tasks:**
1. Record release notes and the rollback path for changed behavior (case identity, triage,
   console flag, anchor).
2. Run a post-implementation review: what worked, what did not, what remains.
3. Move unresolved items to the backlog with owners; close the program.
4. Confirm no commit/push/tag was made without explicit owner request (AGENTS.md).

**Areas:** `docs/improvement-report.md`, `progress.md`, release notes.

**Verify:** release record; no open P0; backlog updated.

**Done when:** the program is closed and follow-ups are recorded.

**Evidence:** `artifacts/reports/improvements/G4/`.

---

## 6. Sequencing and milestones

### 6.1 Milestones

| Milestone | Content | Exit criterion |
|---|---|---|
| M0 — Program ready | P0.1–P0.3 | Owners, protocol hash, baseline snapshot approved |
| M1 — Measurement report | A1–A6 | 138 cases and 46 FN episodes classified; metric invariants in CI |
| M2 — Precision decision | B1–B5 | Calibration result; new holdout `pass`/`fail`/negative published |
| M3 — Performance | C1–C7 | 120-day `≤600 s` or published finding; hashes unchanged |
| M4 — Triage | D1–D5 | Faithful curve; `>+10%` or published negative; production decision |
| M5 — Shift/learning | E1–E7 | Shift result; non-degenerate learning report; holdout decision package |
| M6 — Operations/product | F1–F8 | Drills `pass`/`not_run`; console safety; external evidence recorded |
| M7 — Final gate | G1–G4 | `make verify-improvements`; owner sign-off; report published |

### 6.2 Critical path and parallelization

- **Critical path:** P0.2 → A1/A2/A3 → B1 → B4 → B5 → G1.
- **Performance lane:** C1 → C2/C3 → C4/C5 → C7; independent of metric work, may run in parallel
  with A after P0.3.
- **Triage lane:** D1 → D2 → D3 → D5; depends on A1/A3 but not on B5.
- **Shift/learning lane:** E1/E4/E5 can start after A1; E2/E6 after E1/E5; E3 after E2 + A6;
  E7 conditional on E4/E5.
- **Operations lane:** F1/F2/F3/F4/F5/F6/F7 may start after P0.1/P0.3; F4/F5 need external
  environments; F6 needs security design before UI work; F8 is a decision gate.
- **Do not** run B, D and E tuning on the same evaluation data at the same time. Use separate
  campaign cells and record the confound.

### 6.3 Suggested staffing

Minimum viable team: one evaluation/data engineer, one detection engineer, one performance
engineer, one operations/security engineer and a part-time frontend engineer, plus the owner and
an independent reviewer. If only one engineer is available, run M0 → M1 → M3 → M2 → M4 → M5 →
M6 in that order; do not interleave tuning work.

---

## 7. Verification strategy

### 7.1 Per-work-package checks

Every code change runs the smallest relevant suite, then:

```bash
uv run ruff check src tests scripts
uv run ruff format --check src tests scripts
uv run mypy src
uv run lint-imports
uv run pytest -m 'not db and not compose'
```

Database changes additionally run:

```bash
make migrate-check
make test-db-invariants
```

Console changes additionally run:

```bash
make test-ui
make test-openapi
```

Performance changes additionally run:

```bash
make eval-perf-14d
make test-perf-budget
make verify-replay
```

External/ops changes run the relevant drill and record `pass` or `not_run`:

```bash
make runbook-drills
make phase7-chaos
make phase8-shadow
make compose-smoke
```

### 7.2 Proposed new targets

| Target | Purpose |
|---|---|
| `make eval-diagnostics` | Run A1/A2/A5 diagnostic reports on calibration |
| `make test-eval-diagnostics` | Unit/integration tests for the diagnostics and invariants |
| `make test-eval-invariants` | Metric invariants (unresolved denominator, FP/U split) |
| `make eval-perf-14d` | 14-day/100-SKU performance slice |
| `make test-perf-budget` | Compare the slice against the recorded baseline |
| `make improvement-report` | Assemble the stage reports into `docs/improvement-report.md` |
| `make verify-improvements` | Final program gate (§7.3) |

Implemented on 2026-12-12: `eval-diagnostics`, `test-eval-diagnostics`, `test-eval-invariants`,
`eval-profile`, `eval-perf-14d` and `test-perf-budget`. `improvement-report` and
`verify-improvements` remain G3/G1 deliverables.

### 7.3 Final gate

`make verify-improvements` should run, at minimum:

```
lint typecheck test-imports test test-openapi test-ui test-wms test-pilot test-demo
test-phase7 test-phase8 test-detection test-triage test-learning test-eval
test-recovery test-perf test-eval-invariants test-eval-diagnostics test-perf-budget
migrate-check test-db-invariants security runbook-drills eval-perf-reference verify-replay
```

Docker/pilot/managed/WMS evidence is recorded separately and never inferred. A missing external
check is `not_run`, not a pass.

### 7.4 CI and branch protection

- Add CI jobs for `eval-diagnostics`, `test-eval-invariants`, `test-perf-budget` and `test-ui`
  (if not already required).
- Require on `dev`: lint, typecheck, import-linter, non-DB tests, DB invariants, security,
  OpenAPI, UI, perf budget and docs checks.
- Branch protection is an external repository setting; the owner enables it and records the
  check names in `progress.md`.

---

## 8. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Overfitting the simulator | A detector tuned to Profiles A/B fails in production | Real-data shadow (F5), simulator sensitivity (F7), publish model uncertainty |
| Metric gaming | Precision “improves” by dropping or reclassifying unresolved cases | A3 invariants, pre-registered protocol, reviewer, no unresolved deletion |
| P-hacking after a failed holdout | A claim does not survive replication | P0.2 protocol, max two iterations, publish all variants, new holdout |
| Confounded changes | Results are uninterpretable | One confound at a time; separate campaign cells |
| Determinism regression | Replay/hashes break | Golden/replay after every C change; stop if a hash changes |
| Security regression in the console | New unapproved write path | F6 design gates, per-user identity, approval binding, E2E/security tests |
| External dependency unavailable | Gate cannot be completed | Record `not_run`; assign owner; never infer a pass |
| Performance CI flakiness | False failures | Median of 3, generous 2× budget, record host class |
| Privacy leakage | PII in events/reports | No free text/PII; structured reason codes; security tests |
| Resource contention | Stages slip or are skipped | Publish a reduced sequence (§6.3); do not skip verification |

---

## 9. Definition of done

The program is done when all of the following are true:

1. **Measurement:** A1–A6 reports are published; the 138/46 are classified; metric invariants
   are in CI; no unresolved case can be silently dropped or reclassified.
2. **Precision:** B5 is published as `pass`, `fail` or `finding` on a new pre-registered
   holdout; the original Phase 7 result remains visible; no post-unseal tuning.
3. **Performance:** C7 records `≤600 s` or a published finding; action-log/state hashes are
   unchanged; the 14-day budget is in CI.
4. **Triage:** D5 records the faithful equal-budget result (`>+10%` or negative) and the
   production decision; the ABC-only and oracle controls are published.
5. **Shift/learning:** E1–E6 results are published; learning arms are non-degenerate or the
   result is marked invalid; the learning holdout remains sealed unless a signed decision says
   otherwise.
6. **Operations/product:** F1–F8 are `pass`, `not_run` or explicitly deferred; the console
   decision form is safe or still read-only; external evidence is not inferred.
7. **Verification:** G1 passes; G2 signs; G3 publishes the report and limitations; G4 closes
   with a backlog.
8. **Repository:** `progress.md` is current; docs links work; no secrets/PII; no commit/push
   unless explicitly requested.

---

## 10. Decisions required

1. **Approve this plan and assign owners** for every work package in §4.4.
2. **Authorize a new detection holdout** (and, later, a learning holdout) with a new
   pre-registered protocol and signed access record. If not authorized, B5/E3/E7 are limited to
   calibration-only exploratory results and cannot be claimed as gate passes.
3. **Console decision form scope:** pilot or post-pilot? If pilot, approve the F6 security/ADR
   work before frontend implementation.
4. **Zero-downtime swap:** does any site SLA require it? If no, close F8 as deferred.
5. **Lot-expiry ledger:** approve or reject the separate truth-contract increment; if approved,
   schedule it after the measurement work with its own migration and gate.
6. **External evidence owners:** assign managed PITR (F4), real-site WMS shadow (F5) and
   external anchor (F3) owners and environments.
7. **Count-efficiency gate:** keep the current `>+10% vs ABC` gate or replace it with the
   cost-sensitive portfolio metric? Decide before D5.
8. **Case-identity/deduplication:** approve the behavioral change in B1 and any ADR it needs;
   the policy must not delete audit history.
9. **CI/branch protection:** approve the new required checks and the branch-protection change.
10. **Resource plan:** confirm the minimum team and whether stages may run in parallel.

**Decision record (2026-12-12):** decisions 2–10 were recorded with the recommended conservative
options in [`docs/improvement-governance.md`](improvement-governance.md). In brief: a new
holdout is authorized in principle only after Stage A exits; the console decision form is
post-pilot; zero-downtime swap and the full lot-expiry ledger are deferred; external evidence
owners are assigned but environments are pending; the `>+10%` ABC gate stays primary and the
cost-sensitive/oracle result is secondary; B1 deduplication is approved behind a versioned,
audit-preserving policy; new CI checks and branch protection are approved; and the
single-engineer sequence applies with C parallel to A.

---

## 11. Backlog / deferred

These are explicitly outside this program unless a later decision changes them:

- V-detector, clonal evolution and new detector families.
- Event-contract v2 or any new event type/field.
- Multi-warehouse, broker, cluster, autoscaling or multi-tenant routing.
- Real-WMS assisted writes before F5 and a superseding ADR.
- Zero-downtime projection swap without a site SLA.
- Full lot-expiry ledger unless decision 5 is GO.
- UI redesign beyond the F6 decision form; mobile app; vendor-specific identity provider.
- Production PostgreSQL batching (C6) unless production ingestion is the bottleneck.

---

## Appendix A — Traceability to published findings

| Published finding or obligation | Work packages |
|---|---|
| Primary precision `0.665049` and 138 unresolved cases | A1, A2, A3, B1, B4, B5 |
| Phantom-receipt recall under source outages; substitution task context | B2, B3 |
| Profile-B precision drop `11.68` points; 3 legitimate false alarms | E1, E2, E3 |
| Count efficiency `−33.86%` at the 1.0 budget | D1, D2, D3, D4, D5 |
| Learning arms identical; adaptive arms underperform | E4, E5, E6, E7 |
| Reference workload `4,378.983 s` | C1–C7 |
| Deferred 50×/100× load and Docker notification/WMS-ack chaos | F1, F2 |
| Managed PITR, external anchor and real-site WMS shadow `not_run` | F3, F4, F5 |
| Read-only console for stock-changing decisions | F6 |
| Lot-expiry ledger deferred by ADR-0037 | F8 (decision only) |
| Maintenance-window projection swap, not zero downtime | F8 (decision only) |
| Unresolved-case denominator and anti-gaming rule | A3, P0.2 |
| Governance, model cards and CI branch protection | P0.1, E7, G1, G2 |

## Appendix B — File/area map

| Area | Primary files |
|---|---|
| Evaluation diagnostics | `src/immune/eval/diagnostics.py` (new), `cases.py`, `detection.py`, `metrics.py`, `report.py`, `detection_report.py`, `pooled.py` |
| Case lifecycle/identity | `src/immune/application/case_lifecycle.py`, `cases_v2.py`, `detection.py`, `domain/cases.py`, `application/ports.py` |
| Triage | `src/immune/eval/triage.py`, `src/immune/application/triage.py`, `domain/triage.py`, `scripts/phase7_count_efficiency.py` |
| Performance | `src/immune/adapters/in_memory/event_log.py`, `application/event_time.py`, `event_time_runner.py`, `application/cases_v2.py`, `detectors/features.py` |
| Learning | `src/immune/application/learning.py`, `memory/candidates.py`, `eval/learning.py`, `eval/learning_report.py`, `configs/eval/learning_protocol.v1.yaml` |
| Operations | `scripts/`, `src/immune/application/audit_anchor.py`, `adapters/audit_sinks.py`, `workers/`, `docker-compose.yml`, `docs/runbook.md`, `docs/pilot/` |
| Console/security | `src/immune/ui/`, `frontend/`, `adapters/api/main.py`, `policy/rbac.py`, `contracts/openapi/query.v1.yaml`, `docs/threat-model.md`, `docs/adr/` |
| Tests | `tests/unit`, `tests/property`, `tests/integration`, `tests/integration/db`, `tests/integration/contract`, `tests/perf`, `frontend/src/test` |
| CI/gate | `Makefile`, `.github/workflows/ci.yml`, `progress.md` |

## Appendix C — Evidence result schema

```json
{
  "work_package": "A1",
  "version": 1,
  "commit": "<git sha>",
  "dataset_ids": ["<id>"],
  "result": "pass|fail|finding|not_run|blocked",
  "metrics": {},
  "hashes": {},
  "command": "<exact command>",
  "environment": {
    "migration_head": "0019",
    "python": "3.12",
    "node": "22.24",
    "host": "<host class>"
  },
  "notes": "<short factual note>",
  "no_pii": true
}
```

No secrets, tokens, payloads or personal data. `result` is never inferred; a missing check is
`not_run`.

## Appendix D — Proposed result summary template

| WP | Result | Metric | Evidence | Notes |
|---|---|---|---|---|
| A1 | pass/fail/finding | 138 classified | `<path>` | no metric change |
| A2 | pass/fail/finding | duplicate rate | `<path>` | no suppression yet |
| A3 | pass/fail/finding | precision bounds | `<path>` | invariants in CI |
| B4 | pass/fail/finding | calibration precision | `<path>` | max 2 iterations |
| B5 | pass/fail/finding | holdout precision | `<path>` | no post-unseal tuning |
| C7 | pass/fail/finding | 120-day seconds | `<path>` | hashes unchanged |
| D5 | pass/fail/finding | relative gain | `<path>` | equal minutes |
| E3 | pass/fail/finding | shift points | `<path>` | new holdout |
| F6 | pass/fail/not_run | safety tests | `<path>` | flag/read-only |
| G1 | pass/fail | gate matrix | `<path>` | owner sign-off |
