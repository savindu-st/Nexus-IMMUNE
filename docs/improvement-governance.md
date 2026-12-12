# IMMUNE Improvement Program — Governance

**Version 1.0** · **2026-12-12**
**Status:** Stage 0/A/B/D recorded; decisions 2–10 were recorded on 2026-12-12 using the
recommended conservative options below. B5 remains blocked and the B4/D5 results are negative
findings. Named individuals remain the project owner's record.

This document implements P0.1 of
[`docs/improvement-implementation-plan.md`](improvement-implementation-plan.md). It records
ownership, the decision log, review cadence, no-go rules and the checks that must be
protected before a release. The plan remains the single execution sequence.

## 1. Ownership

Owners are assigned by role. The project owner records named individuals in the project
decision log; no agent invents a person's name. A work package has exactly one accountable
owner role and an independent reviewer role. The reviewer must not be the implementer.

| Work package | Owner role | Reviewer role | Dependencies | Stage status |
|---|---|---|---|---|
| P0.1 | Project owner | Reviewer | — | done (role assignments recorded) |
| P0.2 | Evaluation lead | Reviewer | P0.1 | done (frozen; signatures pending) |
| P0.3 | Evaluation lead | Reviewer | P0.1 | done (environment limits recorded) |
| A1 | Evaluation lead | Reviewer | P0.2, P0.3 | implemented; primary-cell classification blocked |
| A2 | Evaluation lead | Reviewer | A1 | implemented |
| A3 | Evaluation lead | Reviewer | A1, A2 | implemented |
| A4 | Evaluation lead | Reviewer | A3 | implemented |
| A5 | Evaluation lead | Reviewer | A1 | implemented |
| A6 | Evaluation lead + Project owner | Reviewer | P0.2, A1–A5 | readiness implemented; authorized, generation blocked on A1–A5 exit and signatures |
| B1 | Detection lead | Reviewer | A2, A3 | implemented behind disabled policy; demo delta zero |
| B2 | Detection lead | Reviewer | A5 | implemented; gap safety pass, powered recall finding |
| B3 | Detection lead | Reviewer | A5 | implemented; parity pass, substitution negative |
| B4 | Evaluation lead | Reviewer | B1–B3 | implemented; negative finding |
| B5 | Evaluation lead + Project owner | Reviewer | A6, B4 | authorized; blocked on A6/B4 |
| C1 | Performance lead | Reviewer | P0.3 | done (baseline profile published) |
| C2 | Performance lead | Reviewer | C1 | done |
| C3 | Performance lead | Reviewer | C1 | done |
| C4 | Performance lead | Reviewer | C1 | not started |
| C5 | Performance lead | Reviewer | C1 | not started |
| C6 | Performance lead | Reviewer | C1 | deferred (production throughput only) |
| C7 | Performance lead | Reviewer | C2–C5 | implemented; 120-day reference **finding** (2,013.796 s) |
| D1 | Triage lead | Reviewer | A1, A3 | implemented |
| D2 | Triage lead | Reviewer | D1 | implemented |
| D3 | Triage lead | Reviewer | D1, D2 | implemented |
| D4 | Triage lead | Reviewer | D3 | implemented |
| D5 | Triage lead | Reviewer | D2, D3 | implemented; **fail** −74.11% vs ABC; policy unchanged |
| E1 | Evaluation lead | Reviewer | A1 | implemented; finding (7 false alarms / 5,541 events) |
| E2 | Detection lead | Reviewer | E1 | not_run (robust floor exists; powered shift needs E3) |
| E3 | Evaluation lead + Project owner | Reviewer | A6, E2 | blocked on new profile-B holdout |
| E4 | Evaluation lead | Reviewer | A1 | implemented; arms explicitly degenerate/invalid |
| E5 | Evaluation lead | Reviewer | E4 | implemented; label diagnostics, result invalid |
| E6 | Evaluation lead | Reviewer | E5 | implemented; eligible-location IPW |
| E7 | Detection lead | Reviewer | E5, E6 | deferred (invalid comparison) |
| F1 | Operations lead | Reviewer | P0.3 | not_run (Docker required) |
| F2 | Operations lead | Reviewer | P0.3 | not_run (Docker required) |
| F3 | Security lead | Reviewer | P0.3 | local sinks pass; external WORM not_run |
| F4 | Operations lead | Reviewer | P0.3 | not_run (managed PostgreSQL pending) |
| F5 | Operations lead | Reviewer | P0.3 | not_run (real WMS site pending) |
| F6 | Security + Frontend leads | Reviewer | P0.1 | deferred post-pilot (decision 3) |
| F7 | Operations lead | Reviewer | A3, C7 | implemented; metrics/alerts/DR pass locally |
| F8 | Operations + Project owner | Reviewer | A1–A5, decisions 4/5 | deferred/no-go decisions recorded |
| G1 | Reviewer | Project owner | A–F | local checks pass; full matrix `not_run` |
| G2 | Project owner | Reviewer | G1 | pending sign-off |
| G3 | Evaluation lead | Reviewer | G2 | report published |
| G4 | Project owner + Operations lead | Reviewer | G3 | release pending; rollback recorded |

Stage reviewers:

| Stage | Independent reviewer |
|---|---|
| 0 — Program setup | Reviewer |
| A — Measurement integrity | Reviewer + Evaluation lead (cross-check) |
| B — Precision remediation | Reviewer (not the detection lead) |
| C — Performance | Reviewer (not the performance lead) |
| D — Triage | Reviewer (not the triage lead) |
| E — Shift and learning | Reviewer (not the evaluation lead) |
| F — Operations/product | Security lead for F3/F6; Reviewer for the rest |
| G — Verification/release | Project owner |

## 2. Decision log

The plan's §10 decisions are tracked here. `open` means no gate-affecting work that depends
on the decision may start. Decisions 2–10 were recorded on 2026-12-12 using the recommended
conservative options.

| # | Decision | Status | Record |
|---|---|---|---|
| 1 | Approve the plan and assign owners for §4.4 | decided 2026-12-12 | Stage 0/A/C implementation approved; owners are role-assigned in §1; named individuals remain an owner record |
| 2 | Authorize a new detection holdout (and later a learning holdout) with a new pre-registered protocol and signed access record | decided 2026-12-12 | Authorized for a precision claim **only after Stage A exits**. A new protocol and signed access record are required; the opened Phase 7 holdout is not reused and the learning holdout stays sealed. A6 generation remains blocked until A1–A5 classification and the signatures exist |
| 3 | Console decision-form scope: pilot or post-pilot | decided 2026-12-12 | **Post-pilot.** Keep the console read-only until a security-reviewed ADR, per-user OIDC identity, step-up/dual control and the approve/reject/replay/expiry/CSRF E2E tests exist |
| 4 | Zero-downtime projection swap required by a site SLA? | decided 2026-12-12 | **No site SLA.** Keep the maintenance-window swap. F8 zero-downtime is deferred; no dual-write or expand/contract work starts |
| 5 | Lot-expiry ledger truth-contract increment | decided 2026-12-12 | **NO-GO now.** Keep ADR-0037's limitation and the observable corrected-expiry signal. A future ledger needs its own ADR, migration, grants, invariant tests and gate |
| 6 | External evidence owners/environments (managed PITR, real-site WMS, external anchor) | decided 2026-12-12 | Owners assigned: Security lead for F3 anchor; Operations lead for F4 managed PITR and F5 real-site shadow. The actual environments remain pending the owner and are recorded `not_run` until supplied |
| 7 | Count-efficiency gate: keep `>+10%` vs ABC or replace with cost-sensitive portfolio | decided 2026-12-12 | **Keep** the pre-registered `>+10%` relative value gain vs ABC at equal minutes as the primary gate. Publish the cost-sensitive portfolio/oracle results as secondary decision inputs; do not move the gate after seeing results |
| 8 | Case-identity/deduplication behavioral change (B1) | decided 2026-12-12 | **Approved** behind a versioned policy: one primary case per physical episode, extra alarms attached as evidence, no history deleted, deterministic tie-breaks, calibration evaluation. A new holdout decides the claim |
| 9 | New required CI checks and branch protection | decided 2026-12-12 | **Approved.** Require the new `eval-diagnostics` and `perf-budget` jobs plus the existing checks. The owner enables the external repository branch-protection setting; it is not claimed enabled here |
| 10 | Resource plan and parallel stages | decided 2026-12-12 | **Single-engineer sequence** M0 → M1 → M3 → M2 → M4 → M5 → M6. C may run in parallel with A after P0.3. Do not tune B, D and E on the same evaluation data simultaneously |

No-go rules (from plan §2.3) are in force:

- Do not reopen or re-score the opened detection holdout.
- Do not open the learning holdout.
- Do not drop unresolved cases or redefine the primary denominator after seeing results.
- Do not tune the detector, matcher, calibrator or case identity on the opened holdout.
- Do not claim a pass for an unexecuted external check; record `not_run`.
- Do not add a database role or weaken a grant without owner approval and an ADR.

Any exception requires a dated owner decision in this log before the work starts.

## 3. Review cadence

A weekly review records, per stage:

1. Work packages started, completed or blocked.
2. Evidence links under `artifacts/reports/improvements/<WP>/<timestamp>/`.
3. Checks run and checks `not_run`, with the reason.
4. The next decision needed and its owner.
5. Any change to a gate, contract, safety invariant or trust boundary.

The reviewer signs a stage only when every dependency is `done` or explicitly waived. A
missing check never becomes a pass.

## 4. Branch protection

After G1, require these checks on `dev` (and `main` if used):

- `lint` (includes OpenAPI conformance)
- `typecheck`
- `unit`
- `property`
- `contract`
- `golden`
- `recovery`
- `perf`
- `eval`
- `eval-perf`
- `eval-diagnostics` (new A-stage job)
- `perf-budget` (new C7 job)
- `detection`
- `detection-perf`
- `triage`
- `triage-perf`
- `learning`
- `learning-perf`
- `phase7`
- `phase8`
- `replay`
- `db`
- `compose`
- `security`
- `ui`
- `wms`
- `pilot`
- `demo`

Branch protection is an external repository setting. The owner enables it and records the
enabled check names in `progress.md`. This document does not claim protection is enabled.

## 5. Evidence and claims

Every work package writes the evidence layout from plan §4.3. `result.json` uses the
Appendix C schema and one of `pass`, `fail`, `finding`, `not_run` or `blocked`. Reports cite
the frozen protocol hash from `docs/improvement-protocol.md`. No secrets, tokens, payloads,
operator identifiers or free text are written.
