# IMMUNE — Project Status Report

**Audience:** anyone new to the project
**Snapshot:** 12 December 2026
**Status:** Phases 0–7 are complete, verified and signed off. Phase 8 (product and pilot readiness) is **implemented and locally verified**; its evidence is in [`docs/phases/phase-8-report.md`](phases/phase-8-report.md). The Phase 7 primary holdout precision gate failed (0.665049) and profile-B shift is a finding; those results are published unchanged. Docker, managed-PITR and real-site WMS evidence are recorded separately and are not claimed.
**Live source of truth:** [`progress.md`](../progress.md) — this report is a readable snapshot.

> **Post-Phase 8 note (2026-12-12):** the improvement program's Stage 0 (governance,
> protocol, baseline) and Stage A (diagnostics, metric invariants, case-level calibration,
> holdout readiness) plus the C2/C3/C7 performance lane are implemented locally. The 120-day
> reference completed at **2,013.796 s** (600 s target missed → **finding**). The primary
> 412/274/138 cell and 46 FN episodes were not reclassified: the campaign artifacts are absent
> and the opened holdout was not reopened. Decisions 2–11 were recorded on 2026-12-12 with the
> recommended conservative options, and **G2 owner sign-off was recorded**. Stage B–G local
> deliverables are implemented; B4, D5, E1 and the invalid E4/E5 result are published negative
> findings, B5/E3/E7 are blocked or deferred, and external evidence remains open. The full G1
> `make verify-improvements` gate passed as a single target on the host; Docker notification/chaos,
> managed PITR, real-site WMS and external anchor remain separate `not_run` evidence. The program
> report is [`docs/improvement-report.md`](improvement-report.md).
> See [`docs/improvement-governance.md`](improvement-governance.md) and
> [`artifacts/reports/improvements/`](../artifacts/reports/improvements/).

---

## The 30-second version

IMMUNE is a **digital immune system for warehouse inventory**. It watches a warehouse's event
stream, keeps its own belief about what should be on the shelf, spots differences that look like
real problems, packages each problem as an evidence-backed **case**, and routes it to a human.
It **never changes stock on its own**.

So far the project has built and verified the full chain:

```text
warehouse events  ->  digital twin  ->  detection  ->  case + evidence
                                                          |
                                                          v
                          learning  <-  approved action  <-  human + triage
```

Phases 0–7 are verified and signed off. Phase 7's primary precision and count-efficiency
gates failed; those negative results are published unchanged rather than tuned away. Phase 8
makes the system **demo- and pilot-ready**: a complete read-only console, Query v1
finalization, a deterministic turnkey demo, real-WMS adapters verified against a fake WMS,
OIDC/TLS/secrets, retention/backup/audit-anchor/swap operations, dashboards, runbook drills and
the pilot package. Real-WMS assisted writes remain NO-GO.

---

## 1. What problem does IMMUNE solve?

Warehouse records and physical stock drift apart. Scans are missed, receipts are entered but
never put away, counts shrink, items expire, and data arrives late or out of order. Traditional
systems either trust the record or run expensive cycle counts.

IMMUNE takes a different approach:

- It keeps a **digital twin**: an explicit, time-aware belief about stock, locations, lots and
  open obligations.
- It treats silence as weak evidence, not proof. A missing scan is normal.
- It **detects** when the record and reality probably disagree, using explainable rules and
  calibrated statistics.
- It turns alarms into **cases** with immutable evidence, not just alerts.
- It plans the cheapest useful response under a **human capacity budget**, and requires a
  human approval before any stock-changing action.
- It **learns from outcomes** (not from hidden simulation truth) and audits its own performance.

The design goal is not autonomy. The goal is to help a small team spend its limited count and
investigation time where it will prevent the most inventory loss.

---

## 2. How the system fits together

There are four simple planes:

| Plane | Question it answers | Main pieces |
|---|---|---|
| **Evidence** | What do we believe is on the shelf, and why? | Event ingestion, digital twin, obligations, confidence, feature windows |
| **Decision** | What is worth doing next? | Innate rules, adaptive detectors, calibration, cases, severity, triage plans |
| **Control** | Who may change stock? | Human approvals, control writer, WMS adapter, audit chain |
| **Learning** | What should we remember? | Outcome labels, fitness, signature memory, checkpoints, random audits |

The engine can read stock but cannot write it. A stock-changing action needs a **bound, single-use
approval**, and only the control writer is allowed to send it to the warehouse system.

---

## 3. Phase-by-phase progress

| Phase | Theme | State | What it delivers in plain English |
|---|---|---|---|
| **0** | Foundation | ✅ Complete | Repository, event contracts, database, security invariants, CI, Docker Compose, golden-hash test harness |
| **1** | Vertical slice | ✅ Complete | One complete phantom-receipt scenario: simulator → event → case → evidence → UI, with a stable replay hash |
| **2** | Twin and time | ✅ Complete | Event-time twin that copes with late, out-of-order and missing events; corrections, snapshots and recovery; source health |
| **3** | Evaluation spine | ✅ Complete | Warehouse simulator with a separate observed-scan layer, sealed ground truth, datasets, matcher, metrics, ABC baseline, sealed holdout |
| **4** | Detection | ✅ Complete · signed off 2026-12-08 | Innate rules, feature pipeline, hierarchical baseline, detector zoo, calibration, tournament, evidence cards, artifact registry, alarms API/UI |
| **5** | Triage and control | ✅ Complete · signed off 2026-12-08 | Case lifecycle, severity/cost policy, shift capacity plans, immutable approvals, control-writer saga, audit verification, shadow/assisted modes |
| **6** | Learning | ✅ Complete · signed off 2026-12-08 | Outcome-only labels, fitness/credit, signature memory, checkpoint promotion/rollback/retirement, random audits with IPW, learning API/UI/report |
| **7** | Evaluation at scale | 🟡 Core implemented — full campaign/holdout/Docker drills pending | Large pre-registered evaluation, distribution shift, ablations, chaos/stress, archive restore, DLQ replay, reports with confidence intervals |
| **8** | Product and pilot readiness | ⬜ Not started | Complete UI/API, real WMS adapter, OIDC/TLS/secrets/backup, one-command demo, runbooks and drills, pilot package |

Every completed phase has a written report under [`docs/phases/`](phases/) and, where a design
decision was needed, a numbered Architecture Decision Record under [`docs/adr/`](adr/).

---

## 4. What is actually working today

### It runs end to end

A single command can seed a simulated warehouse, stream events through the system and produce
cases, evidence, plans and reports in memory or in PostgreSQL. The same input produces the same
canonical hashes, which is how the project proves replay determinism.

### It detects several real failure patterns

The detection layer includes explainable innate rules for patterns such as:

- phantom receipts and overdue putaway,
- duplicate serials and negative available stock,
- wrong-location stock and substitution mismatches,
- expiry drift and recurring shrink,
- cold-chain and dwell-time problems.

On top of those rules, the project built a calibrated statistical baseline and a zoo of adaptive
detectors. A pre-registered **tournament** decides which detector families earn their place.

### It turns alarms into safe action

Alarms become cases with severity and cost. Triage builds a shift-level plan that ranks work by
benefit per minute, respecting controller, supervisor and QA capacity. Any stock-changing action
requires a human approval bound to the exact target and parameters. The control writer records a
saga around the WMS call, and the audit log is append-only and hash-chained.

### It learns without cheating

Learning uses **case outcomes only** — `human` or `sim_operator`. Hidden simulator truth is
rejected by both the API and the database grants. Open cases are censored rather than counted as
failures. Random audits sample locations independently of alarms, and the report applies inverse
probability weighting (IPW) so the audit estimate is not biased toward easy cases.

### It is verified

The latest full gate, `make verify-phase6`, passed in the user environment. The evidence includes:

| Check | Result |
|---|---|
| Lint and formatting | Ruff clean |
| Type checking | mypy clean, **123 files** |
| Dependency rule | import-linter **6/6** contracts kept |
| Phase 6 gate tests | **166** unit, 10 property, 34 contract, 9 golden, 25 API, 33 learning, 2 learning-perf, 30 triage, 44 eval, 2 recovery, 3 perf, **81 database**, 4 security |
| Database migrations | Head `0017`; empty-database migration check passed |
| Security | Secret scan clean; `pip-audit` found no known vulnerabilities |
| Docker Compose | `immune:phase6` built; postgres, api, worker, control-writer, simulator and ui healthy; migrate at `0017`; API/UI/learning/metrics/audit probes pass |
| Learning performance | 10,000 labels × 20 candidates in 0.014 s; 2,000-resample IPW in 0.291 s |

**Caveat:** the GitHub-hosted CI run has not been recorded from this environment, and branch
protection for the required checks is still to be enabled. Local equivalents pass.

---

## 5. How well does it work? (read the caveats)

The project publishes negative and underpowered results instead of hiding them.

| Measurement | Result | How to read it |
|---|---|---|
| Demo detection (`eval-demo-a`) | Precision **0.889**, recall **1.000** | A small demo with roughly one example per failure type. Good as a smoke test, not proof of field performance. |
| Powered detection (`eval-calibration-a`, 240 episodes) | Precision **0.694**, recall **0.842** | 30 injected episodes per archetype. The overall 300-episode target was not met, so the primary interval is labelled exploratory. |
| Shifted detection (`eval-calibration-b`) | Precision **0.551**, recall **0.763** | The same detectors under deliberately changed conditions. Performance drops, as expected; this is reported separately. |
| Learning demo | Precision 0.889 / recall 1.000 in all three arms; fitness **0.800**; IPW recall **0.889**; negative-control fitness **0.750** | Phase 6 does not retrain detectors, so learning-on/off/frozen arms are identical by construction. This proves the pipeline, not a learning win. The learning holdout remains sealed. |
| Triage vs ABC baseline (equal budget) | Triage and detection-only found **46,000**; ABC found **72,500**; random found **20,500** (cents at the 1.0 budget point) | A **negative finding**: in the demo, triage did not beat the simple cycle-count baseline. Published honestly. |
| 120-day performance slice | 400 SKUs / 172,801 ticks in **8.9 minutes** | Meets the 10-minute target for this reduced workload. The full ~720k-event reference workload projects to about **27 minutes** and is a recorded finding. |

The detector tournament selected the **innate-only** arm, and the Stage 2 families were disabled
by the pre-registered rule because they did not earn their place on the calibration split.

---

## 6. Safety guarantees that already hold

These are enforced in code, contracts and the database — not just documentation:

- **No unapproved stock write.** A control event is rejected by a PostgreSQL trigger unless a
  bound, single-use approval is reserved and consumed.
- **Approvals are immutable.** Reuse, deletion and mutation are rejected. Requester
  self-approval is blocked by the separation-of-duties rule.
- **The public API cannot write control events.** Only the control-writer path may do so.
- **The audit log is append-only and hash-chained.** Tampering with a row breaks verification.
- **Hidden truth is isolated.** Engine roles have no grants on the `sim_truth` schema, and
  truth-derived labels are rejected at the API and database.
- **Privacy is built into the schema.** No operator, employee, user or device identifiers and no
  free-text notes in events. Approver identity is the documented exception and lives in a
  separate access-controlled audit table.
- **Replay is deterministic.** The same scenario must produce the same canonical action-log and
  state hashes; this is tested, including in-memory versus PostgreSQL parity.

---

## 7. What needs to happen next

### 7.1 Immediate housekeeping

1. **Phase 4–6 documents are signed off (2026-12-08).** The Phase 4/5/6 reports, ADR-0017 to
   ADR-0026, `docs/detection.md`, `docs/triage.md` and `docs/learning.md` have been reviewed and
   signed off. The detection and learning holdouts remain sealed.
2. **Phase 6 is committed.** Phases 0–6 are committed on `dev` at `661ca9e`. Phase 7 core
   implementation is uncommitted on top of `4af5a92`, and nothing has been pushed.
3. **Enable branch protection.** The CI workflow defines the required jobs
   (`lint`, `typecheck`, `unit`, `property`, `contract`, `golden`, `db`, `eval`, `eval-perf`,
   `detection`, `detection-perf`, `triage`, `triage-perf`, `learning`, `learning-perf`,
   `recovery`, `perf`, `phase7`, `replay`, `compose`, `security`). The GitHub-hosted run and
   branch protection still need to be recorded.
4. **Decide on the learning holdout.** Opening it requires the pre-registered protocol hash and a
   signed access record. The detection holdout must stay sealed until Phase 7.
5. **Close or waive the Phase 2 recovery follow-ups.** The literal
   kill-between-snapshot-and-cursor fault injection and the `BOUND_EXCEEDED` path are still
   open. They should be settled before chaos testing.
6. **Decide on the full lot-expiry ledger.** Expiry and shrink currently use injection truth
   parameters plus observable signals; a full physical/observed lot-expiry ledger is still a
   Phase 7/8 decision.
7. **Execute the Phase 7 gate.** The plan is
   [`docs/phases/phase-7-evaluation-at-scale.md`](phases/phase-7-evaluation-at-scale.md); the
   implementation evidence and `not_run` items are in
   [`docs/phases/phase-7-report.md`](phases/phase-7-report.md). Apply migration `0018`, generate
   and sign the powered holdout, run the full campaign and publish every gate.

### 7.2 Phase 7 — Evaluation at scale

This is the current build phase. Its job is to produce defensible evidence, not new demo
features. The execution baseline is
[`docs/phases/phase-7-evaluation-at-scale.md`](phases/phase-7-evaluation-at-scale.md); the
implementation evidence and `not_run` items are in
[`docs/phases/phase-7-report.md`](phases/phase-7-report.md). Core code, migration `0018`,
tests and the reduced campaign are implemented; the full ten-seed campaign, powered holdout
unseal and Docker-only drills remain.

- **Pre-register the evaluation** — freeze protocol, metrics, thresholds, power analysis,
  minimum episode count, design effect, tournament multiplicity and distribution-shift limits
  before looking at the holdout.
- **Open the detection holdout once** under the signed unseal record.
- **Scale up** — multiple seeds, scenarios, noise profiles and ablations, run in a process pool.
- **Test distribution shift and negative controls** — tune on noise profile A, evaluate on
  profile B; shuffled labels, random alarms and detector ablations.
- **Stress and chaos** — 40% missing scans, duplicates, out-of-order events, source outages,
  quiet nights, 50–100× load, process kills, database restarts, lost notifications, WMS
  acknowledgement loss.
- **Prove recovery** — archive restore, DLQ replay and projection rebuild; end-of-run
  incremental state must equal full replay.
- **Report honestly** — Wilson intervals for proportions, cluster bootstrap by episode/run,
  per-archetype results, injection-only and all-truth metrics side by side, effective sample
  size, negative results, run manifests.
- **Finish the performance target** — bring the full reference workload under 10 minutes.
- **Move deferred learning work here** — a dedicated learning worker and a production online
  audit scheduler; clonal/V-detector evolution remains a research spike.

### 7.3 Phase 8 — Product and pilot readiness

**Status:** implemented and locally verified. Evidence:
[`docs/phases/phase-8-report.md`](phases/phase-8-report.md); plan:
[`docs/phases/phase-8-product-and-pilot-readiness.md`](phases/phase-8-product-and-pilot-readiness.md).

- **Console** — queue, case detail, evidence cards, provisional/final markers, plan revisions,
  capacity math, deferred/suppressed reasons, learning/fitness, audit and scenario pages.
- **Query API** — cursor pagination, RFC 7807 everywhere, OpenAPI/UI conformance and examples.
- **WMS** — HTTP read/write adapters with credentials, external idempotency and
  query-before-retry; fake-WMS fault matrix. Real-WMS assisted writes remain NO-GO.
- **Pilot operations** — OIDC, RBAC, TLS, env/file secrets, audit anchor, backup/PITR guidance,
  retention scheduling, DLQ replay, projection rebuild and maintenance-window swap.
- **Turnkey demo** — one-command Compose with seeded 7-day slices and deterministic replay.
- **Docs and runbook** — full runbook, threat model, demo script, known limitations, pilot
  package and ADR-0031..0037; local drills exercised.
- **Assisted-mode evidence** — fake-WMS shadow harness; a real-site period is `not_run`.
- **Pilot package** — same images, managed PostgreSQL, deployment/security/backup/Kubernetes
  guidance.

### 7.4 Definition of done

The implementation plan defines done as, among other things:

- all acceptance gates evaluated with confidence intervals;
- `docker compose up` runs the scenarios from a clean checkout;
- `make eval` produces the full statistical report;
- `make verify-replay` produces identical action-log and evidence hashes;
- long-episode, outage, late-correction, duplicate, kill/restart, notification-loss,
  WMS-ack-loss and 50–100× stress tests pass;
- zero unapproved writes and 100% evidence cards;
- archive restore, DLQ replay and projection rebuild are exercised;
- the learning-on/off report is published, including negative results;
- architecture, event contract, evaluation protocol, ADRs and runbook are complete.

---

## 8. Known limitations worth knowing up front

| Limitation | Why it matters |
|---|---|
| The **detection holdout was opened once**; the **learning holdout remains sealed** | The detection result is final and must not be reopened or tuned. The learning result is exploratory; opening its holdout needs a separate signed record. |
| The powered holdout is adequately powered, but the **primary precision gate failed** (0.665049) | Do not quote the point estimate as field accuracy or a pass. The failure is published unchanged. |
| The **innate-only** detector arm won; adaptive families were disabled | This is a real result, not a bug. Adaptive detectors may return only if they earn their place in a future tournament. |
| **Triage lost to the ABC baseline** | The Phase 7 count-efficiency gate failed at −33.86%; the equal-budget curve is a published negative finding at scale. |
| Phase 6 **does not retrain detectors** | Learning validates labels, fitness, memory, checkpoints and audits. Actual model adaptation is a future increment. |
| The **learning demo is not the learning holdout** | Its arms are identical by construction. It proves plumbing, not lift. |
| The **demo audit frame is derived from case geography** | The IPW estimator is correct on a known population, but production must use the eligible-location frame. |
| **Real-WMS writes are disabled** | ADR-0022 and ADR-0037 record GO for the fake-WMS test path and NO-GO for a real WMS. The HTTP adapter is contract-verified against a fake WMS only; a real-site shadow period and a superseding ADR are required. |
| **The console is read-only** | The Phase 8 console renders the queue, case, evidence, plan, learning, audit and scenarios from the API. Approvals remain explicit API/CLI actions; a decision form is post-pilot. |
| **Phantom-receipt recall drops under source outages** (10/30 in the powered run) | Detector quality depends on source health; this is a recorded limitation. |
| The **full reference workload misses the target** at 4,378.983 s (72.98 min) | The 600 s target is a measured finding, not a pass. Phase 8 does not re-run or claim it. |
| **Projection swap is a maintenance-window operation** | Archive restore, DLQ replay and headless rebuild pass; the Phase 8 pointer swap has hash equality and rollback and does **not** claim zero downtime. |
| **GitHub-hosted CI and branch protection are not recorded** | Local gates pass, but the remote enforcement story is incomplete. |
| Phase 7 is committed at `a0b1d2c` but **not pushed** | A newcomer should not assume the verified state is on `origin` yet. |
| Phase 8 is **locally verified, with environment-dependent drills separate** | Docker Compose, managed PITR and a real-site WMS shadow period are `not_run` in this environment; they never become a pass. Real-WMS assisted writes remain NO-GO. |

---

## 9. Mini glossary

| Term | Meaning |
|---|---|
| **Event** | An immutable fact from the warehouse: receipt, move, count, scan, approval, and so on. |
| **Twin** | The system's current belief about stock, locations, lots and open obligations, rebuilt from events. |
| **Obligation** | Something that should happen but has not yet: e.g., a receipt should be put away. |
| **Case** | The unit of human work. A case groups alarms and evidence for one real-world problem. |
| **Evidence card** | An immutable snapshot of why the system raised a case: features, thresholds, event IDs, detector version. |
| **Triage** | Ranking cases by benefit per minute under a limited human capacity budget. |
| **Approval** | A human decision bound to an exact action, target and parameter set; single-use and time-limited. |
| **Control writer** | The only component allowed to send an approved stock action to the WMS. |
| **Truth store (`sim_truth`)** | The simulator's hidden knowledge of what physically happened. Engine roles cannot read it. |
| **Holdout** | A dataset kept sealed until the evaluation protocol is pre-registered, so it cannot be tuned against. |
| **Calibration** | Turning raw detector scores into probabilities that mean what they say. |
| **IPW** | Inverse probability weighting: a statistical correction so random audits represent the whole warehouse, not just easy locations. |
| **Checkpoint** | A controlled moment where candidate detector settings can be promoted, rolled back or retired. |

---

## 10. Where to start as a new contributor

Read in this order:

1. [`README.md`](../README.md) — what the project is and how to run it.
2. [`docs/architecture.md`](architecture.md) — the normative system design.
3. [`docs/implementation-plan.md`](implementation-plan.md) — the nine phases and their gates.
4. The latest phase report: [`docs/phases/phase-7-report.md`](phases/phase-7-report.md).
5. The Phase 8 execution plan: [`docs/phases/phase-8-product-and-pilot-readiness.md`](phases/phase-8-product-and-pilot-readiness.md).
6. [`progress.md`](../progress.md) — the detailed, dated work log. This is the live state.
7. [`docs/adr/README.md`](adr/README.md) — the decision index.

Useful commands:

```bash
make setup              # install the locked environment
make lint               # Ruff check + format check
make typecheck          # mypy
make test               # unit, property, contract and golden suites
make demo               # Phase 1 phantom-receipt slice (in memory)
make eval-demo          # Phase 3 dataset and evaluation reports
make detect-eval        # Phase 4 detection tournament
make triage-eval        # Phase 5 equal-budget triage curve
make learning-eval      # Phase 6 learning report (demo split; holdout sealed)
make verify-phase6      # full Phase 6 gate
docker compose up --build --wait   # full local stack
```

**Reminder:** this report is a snapshot. When in doubt, `progress.md` wins.
