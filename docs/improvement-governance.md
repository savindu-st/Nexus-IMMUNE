# IMMUNE Improvement Program — Governance

**Version 1.2** · **2026-12-12**
**Status:** Stages 0/A/B/D recorded; local E/F/G deliverables completed. **G2 owner sign-off
recorded 2026-12-12**; the full **G1 `make verify-improvements` gate passed** as a single target;
G4 is closed for local release. B5/E3/E7 remain blocked or deferred; Docker notification/chaos,
managed PITR, real-site WMS and external anchor remain separate `not_run` evidence. No holdout
was reopened. No push, tag or release was made.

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
| P0.2 | Evaluation lead | Reviewer | P0.1 | done (frozen; owner sign-off recorded 2026-12-12) |
| P0.3 | Evaluation lead | Reviewer | P0.1 | done (environment limits recorded) |
| A1 | Evaluation lead | Reviewer | P0.2, P0.3 | implemented; primary-cell classification blocked |
| A2 | Evaluation lead | Reviewer | A1 | implemented |
| A3 | Evaluation lead | Reviewer | A1, A2 | implemented |
| A4 | Evaluation lead | Reviewer | A3 | implemented |
| A5 | Evaluation lead | Reviewer | A1 | implemented |
| A6 | Evaluation lead + Project owner | Reviewer | P0.2, A1–A5 | readiness implemented; authorized, generation blocked on A1–A5 exit |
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
| G1 | Reviewer | Project owner | A–F | **pass** — `make verify-improvements` passed as a single target on the host; Docker/managed PITR/real-site WMS/external anchor separate |
| G2 | Project owner | Reviewer | G1 | **signed off 2026-12-12** for the local scope and published negative findings |
| G3 | Evaluation lead | Reviewer | G2 | report published and updated for sign-off |
| G4 | Project owner + Operations lead | Reviewer | G3 | closed for local release; no push/tag/release |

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
| 2 | Authorize a new detection holdout (and later a learning holdout) with a new pre-registered protocol and signed access record | decided 2026-12-12 | Authorized for a precision claim **only after Stage A exits**. A new protocol and signed access record are required; the opened Phase 7 holdout is not reused and the learning holdout stays sealed. A6 generation remains blocked until A1–A5 classification; the protocol is frozen and owner-signed |
| 3 | Console decision-form scope: pilot or post-pilot | decided 2026-12-12 | **Post-pilot.** Keep the console read-only until a security-reviewed ADR, per-user OIDC identity, step-up/dual control and the approve/reject/replay/expiry/CSRF E2E tests exist |
| 4 | Zero-downtime projection swap required by a site SLA? | decided 2026-12-12 | **No site SLA.** Keep the maintenance-window swap. F8 zero-downtime is deferred; no dual-write or expand/contract work starts |
| 5 | Lot-expiry ledger truth-contract increment | decided 2026-12-12 | **NO-GO now.** Keep ADR-0037's limitation and the observable corrected-expiry signal. A future ledger needs its own ADR, migration, grants, invariant tests and gate |
| 6 | External evidence owners/environments (managed PITR, real-site WMS, external anchor) | decided 2026-12-12 | Owners assigned: Security lead for F3 anchor; Operations lead for F4 managed PITR and F5 real-site shadow. The actual environments remain pending the owner and are recorded `not_run` until supplied |
| 7 | Count-efficiency gate: keep `>+10%` vs ABC or replace with cost-sensitive portfolio | decided 2026-12-12 | **Keep** the pre-registered `>+10%` relative value gain vs ABC at equal minutes as the primary gate. Publish the cost-sensitive portfolio/oracle results as secondary decision inputs; do not move the gate after seeing results |
| 8 | Case-identity/deduplication behavioral change (B1) | decided 2026-12-12 | **Approved** behind a versioned policy: one primary case per physical episode, extra alarms attached as evidence, no history deleted, deterministic tie-breaks, calibration evaluation. A new holdout decides the claim |
| 9 | New required CI checks and branch protection | decided 2026-12-12 | **Approved.** Require the new `eval-diagnostics` and `perf-budget` jobs plus the existing checks. The owner enables the external repository branch-protection setting; it is not claimed enabled here |
| 10 | Resource plan and parallel stages | decided 2026-12-12 | **Single-engineer sequence** M0 → M1 → M3 → M2 → M4 → M5 → M6. C may run in parallel with A after P0.3. Do not tune B, D and E on the same evaluation data simultaneously |
| 11 | Close the local program after G2 | signed 2026-12-12 | Owner accepted the local G1 evidence and the published negative findings. B5/E3/E7 stay blocked/deferred under decision 2 and the stop/go rule; G1 later passed as a single target; Docker notification/chaos, managed PITR, real-site WMS and external anchor stay `not_run`; C4–C6 stay performance backlog; no push, tag or release |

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

## 6. Owner sign-off and closure record

| Field | Record |
|---|---|
| Work package | G2 — independent review and owner sign-off |
| Date | 2026-12-12 |
| Signer | Project owner (this session) |
| Scope | Local implementation, tests, diagnostics, performance finding, published negative findings and local release/rollback record |
| Excluded | B5/E3/E7 holdout claims; full G1 DB/Docker/Node matrix; F1/F2/F4/F5 external drills; F6 post-pilot work |
| Conditions | Keep the opened detection holdout closed and the learning holdout sealed; publish negative results unchanged; record external checks as `not_run`, never as a pass |
| Evidence | `artifacts/reports/improvements/G2/20261212T140729Z/`, `artifacts/reports/improvements/G1/20261212T150105Z/`, [`improvement-report.md`](improvement-report.md), this document |

### 6.1 Why the remaining items are not “completed”

- **B5/E3:** the precision/shift claim needs a fresh pre-registered holdout. B4 is a negative
  calibration result; the stop/go rule says publish it and do not open a new holdout to fish.
  Stage A also did not exit because the primary campaign artifacts are absent, so the primary
  classification cannot be reconstructed without reopening the old holdout. Decision 2 remains
  recorded but unexercised.
- **E7:** the learning arms are explicitly invalid (`result_valid: false`) because they are
  identical by construction. Expanding candidates before fixing the comparison would waste the
  calibration budget and produce another uninterpretable result.
- **F1/F2/F4/F5:** Docker/Compose, managed PostgreSQL and a real WMS site are not available in
  this environment. The local fake-WMS, in-process chaos and local backup/restore tests are
  useful but do not substitute for the external drills, so the result is `not_run`.
- **F6:** decision 3 keeps the console decision form post-pilot. The current console remains
  read-only, which is the safe state until the identity/approval design is reviewed.
- **C4–C6:** C7 already produced a 2.17× improvement, but still misses the 600 s target. Further
  optimization needs a fresh profile of the current build; it is a separate performance
  initiative, not a sign-off blocker.
- **G1:** the full `make verify-improvements` gate passed as a single target on the host with the
  Compose PostgreSQL URL. Docker notification/chaos, managed PITR, real-site WMS and external
  anchor remain separate `not_run` evidence; they are not inferred from the gate.
- **G4:** the release record is closed locally. No commit, push, tag or deployment was made in
  this turn; that remains an explicit owner action.
