# Phase 8 — Product and Pilot Readiness: Verification Report

**Version 1.3** · **2026-12-10**
**Plan:** [`phase-8-product-and-pilot-readiness.md`](phase-8-product-and-pilot-readiness.md)
**Status:** Implementation complete; `make verify-phase8` passed as a single target on
2026-12-09 and again post-fix on 2026-12-10. The operator backup drill exposed a `pg_restore`
argument bug and then a newer-client `transaction_timeout` header; both are fixed and covered
by regression tests, and the restore drill passes. **Owner sign-off pending.**
Environment-dependent evidence is recorded `not_run` and is not claimed as a pass.

## 1. Outcome

Phase 8 makes IMMUNE runnable by a reviewer and trustworthy to an operator. The console,
Query API v1, deterministic demo, real-WMS adapters, pilot identity/transport/secrets, audit
anchoring, retention/backup/swap operations, dashboards, runbook and pilot package are
implemented. The Phase 7 failures and findings are published unchanged.

**Not claimed:** Docker Compose health (probes not run in this evidence pass), managed
PostgreSQL PITR (no managed instance), a real-site WMS shadow period (no site), 50×/100×
load and Docker notification/WMS-ack chaos (owner deferral), and real-WMS assisted writes
(NO-GO, ADR-0022/ADR-0037).

## 2. Gate evidence

| Gate | Result | Evidence |
|---|---|---|
| Query v1 pagination on every collection; malformed cursors 422 | **pass** | `test_query_api.py`, `test_phase8_pagination.py`, `test_problem_details.py` |
| RFC 7807 on every failure class | **pass** | `test_problem_details.py` (400, 401, 403, 404, 405, 409, 415, 422, 429, 500, 503) |
| OpenAPI/UI conformance | **pass** | `scripts/check_openapi.py`: 39 documented = 39 app operations; `test_ui_contract.py` 8 tests |
| Console pages from seeded data with empty/error/unavailable states | **pass** | `test_ui.py`, `test_ui_contract.py`; page renderers and fixture integration |
| UI imports no domain/application/adapter | **pass** | `test_ui_contract.py` AST check; import-linter 6/6 |
| Turnkey demo seeds and plays all scenarios offline | **pass (in-process)** | `test_demo_seed.py` (3), `test_phase8_end_to_end.py` (2), `test_demo_api.py` (4). Docker Compose: **not_run** |
| Player deterministic; pause/resume/reset idempotent; reset never deletes | **pass** | `test_scenario_player.py` (5); reset rewrites ids only |
| Fake-WMS fault matrix and no double-write | **pass** | `test_wms_adapters.py` 12: success, timeout, lost ack, duplicate, 5xx, 409, 401, malformed, cache, degraded |
| Shadow harness: zero unapproved writes, evidence, parity, one write | **pass** | `scripts/phase8_assisted_shadow.py` all checks true; real site `not_run` |
| OIDC negative matrix; demo header refused; RBAC | **pass** | `test_oidc.py` 11; `test_secrets.py` 3 |
| TLS/security headers; app not public | **pass (config)** | `compose.pilot.yaml`, `ops/pilot/Caddyfile`; probe **not_run** |
| Secrets fail closed; no secret in logs/reports | **pass** | `test_secrets.py`; `scripts/check_secrets.py` clean |
| Audit chain/anchor verify; append-only; mismatch incident | **pass** | `test_phase8_pilot.py` (5 DB); `test_audit_chain.py` |
| Retention dry-run/apply, archive-before-delete, no app DELETE | **pass** | `test_phase8_pilot.py`; runbook drills retention dry-run/apply **pass** |
| Backup/restore | **pass** | Operator run 2026-12-09T18:53Z: PostgreSQL 16.4 dump/restore into a fresh `immune_restore`; SHA verified, 2 events, audit chain/anchor ok, expected/actual state hash equal; newer-client `transaction_timeout` header tolerated alone, all other restore errors fail |
| DLQ replay, archive restore, rebuild/swap | **pass** | runbook drills; `test_phase7_dlq.py`, `test_phase8_pilot.py` |
| Approval SLA visible and alertable | **pass** | queue fields, `immune_approvals_due`, `immune_approval_sla_breaches_total`, alerts |
| Dashboards/alerts name existing metrics | **pass** | `test_observability.py` (4) |
| Local runbook drills pass or explicitly `not_run` | **pass** | `artifacts/reports/phase8/runbook_drills.json` |
| `make eval` demo report and replay equality | **pass** | `immune.eval demo`; `scripts/verify_replay.py` `replay_equal=true` |
| Migration `0019`, no event/truth change | **pass** | `migrate-check` head `0019`; 93 DB tests; schemas unchanged |
| Phase 7 findings published unchanged | **pass** | §5 below; demo, pilot package and known limitations |
| `make verify-phase8` single target | **pass (post-fix)** | Operator reran it after the restore fixes and reported `Phase 8 verification complete (Docker, managed PITR and real-site WMS drills are recorded separately).` Covers the 415 non-DB tests, restore fixes and the operator-confirmed backup/restore drill |

## 3. Verification commands and results

| Check | Result |
|---|---|
| Ruff check + format check | clean (283 files) |
| mypy | 151 files, no issues |
| import-linter | 6/6 contracts kept |
| Non-DB tests (`pytest -m 'not db and not compose'`) | **415 passed**, 94 deselected (post-fix suite) |
| DB tests (`pytest -m db tests/integration/db`) | **93 passed** at head `0019` |
| UI suite | 9 passed |
| WMS suite | 12 passed |
| Pilot suite | 14 passed |
| Demo suite | 13 passed |
| Phase 8 suite | 3 passed |
| OpenAPI conformance | 39 documented = 39 app; ok |
| `migrate-check` from an empty database | applied cleanly; head `0019` |
| Runbook drills | Operator run: DLQ, archive restore, backup/restore (with the expected `transaction_timeout` note), retention dry-run/apply, rebuild, swap, anchor, SLA **pass**; Docker/managed/load **not_run** |
| Shadow harness | all four checks true; real-site **not_run** |
| `make eval` / `immune.eval demo` | demo report written; not re-scored |
| `verify-replay` | `replay_equal=true` |
| Secret scan / dependency audit | clean / no known vulnerabilities |
| `make verify-phase8` post-fix single target | **pass** — operator reported `Phase 8 verification complete (Docker, managed PITR and real-site WMS drills are recorded separately).` on 2026-12-10 |

## 4. What was implemented

- **API:** opaque cursors on every collection, family-filtered alarms before pagination,
  RFC 7807 catalogue, audit list/verify with anchor status, OpenAPI conformance and UI contract.
- **UI:** queue, case/evidence, plan/capacity, learning/fitness, audit and scenario pages;
  filters, paging, empty/error/unavailable states; CSRF-protected demo mutations.
- **Demo:** 7-day profile A/B/chaos plus legitimate control; seed manifests; deterministic
  player; demo-only admin API; Compose `seed`/`simulator`/`maintenance` services.
- **WMS:** HTTP task context and writer; stable external idempotency; query-before-retry;
  fake WMS; shadow harness; ADR-0037.
- **Security:** generic OIDC, RBAC map, TLS proxy, HSTS/CSP headers, env/file secrets,
  fail-closed pilot startup, append-only audit anchor ledger.
- **Operations:** migration `0019`; retention scheduler; local backup/restore scripts; PITR
  guidance; DLQ/rebuild/swap commands; Prometheus rules; Grafana dashboard; runbook drills.
- **Docs:** ADR-0031..0037, full runbook, threat model, demo script, known limitations, API
  errors, pilot package, Kubernetes path.

## 5. Phase 7 findings (published unchanged)

| Finding | Value | Treatment |
|---|---|---|
| Primary holdout precision | **0.665049** (0.618932–0.708738) | **fail**; not re-scored |
| Primary holdout recall | **0.856250** (0.815625–0.893750) | pass |
| Count efficiency | **−33.86%** (CI −56.76% to −12.04%) | **fail**; negative finding |
| Profile-B precision | **0.548293**, recall **0.786458**, drop **11.6755 points** | **finding**; A/B reported separately |
| Learning | identical arms by construction; holdout sealed | **exploratory**; no lift claim |
| Reference workload | **4,378.983 s** (72.98 min) | **finding**; 600 s target missed |
| Stress/chaos | 50×/100× and Docker notification/WMS-ack | **partial by owner deferral** |

## 6. `not_run` and environment-dependent items

| Item | Reason | Consequence |
|---|---|---|
| Docker Compose demo/pilot health and probe | probes were not run in this evidence pass | Compose files and config test are written; health is not claimed |
| `immune:phase8` image build | same | image tag and build config are written; build is not claimed |
| Managed PostgreSQL PITR | no managed instance | documented; local drill required; PITR `not_run` |
| Real-site WMS shadow period | no site | real-WMS assisted writes **NO-GO** |
| 50×/100× load; Docker notification/WMS-ack chaos | Phase 7 owner deferral | partial finding remains |
| Branch protection/CI remote run | `gh`/GitHub runner not available here | jobs are defined; remote enforcement is external |

## 7. Owner decisions applied

The recommended defaults in plan §14 were applied: keep the stdlib console, read-only console,
HTTP adapters + fake WMS with real-site NO-GO, generic OIDC, proxy TLS, env/file secrets,
local backup + PITR documentation, migration `0019` ledger, maintenance-window swap, three
demo scenarios plus control, `/v1/demo` mounted only in demo, defer the lot-expiry ledger,
keep checkpoint execution in the existing worker, carry the Phase 7 findings, keep the chaos
deferral and keep `make eval` as the demo report.

## 8. Definition of done

- [x] The console renders queue, case, evidence, plan, learning, audit and scenarios from the
      API, with empty/error/unavailable states.
- [x] Query v1 is final for this phase; cursors and RFC 7807 are enforced; the UI contract
      test passes.
- [x] The player is deterministic; pause/resume/reset pass; reset never deletes.
- [x] Fake-WMS fault tests pass; the shadow report exists; real-WMS writes are NO-GO.
- [x] OIDC/RBAC/TLS/secrets/anchor pass local negative tests; pilot startup fails closed.
- [x] Retention, DLQ, archive restore, rebuild/swap and approval SLA are exercised locally;
      backup/restore passes with real PostgreSQL 16.4 `pg_dump`/`pg_restore` clients.
- [x] Dashboards and alerts reference existing metrics.
- [x] Runbook, threat model, demo script, known limitations and pilot package are written.
- [x] `make eval`, `verify-replay` and `make verify-phase8` pass locally as a single target;
      the post-fix gate includes the restore fixes, the 415-test suite and the passing drill.
- [x] Migration `0019` is at head; no event/truth change and no new role.
- [x] Phase 7 findings are published unchanged.
- [ ] **Owner sign-off of this report** (pending).
- [ ] Docker Compose proof, managed PITR and a real-site shadow period (environment-dependent;
      `not_run`).

## 9. Sign-off

Prepared by the implementation agent on 2026-12-09 and revised on 2026-12-10. The local
evidence is attached above and in `artifacts/reports/phase8/`. The operator ran
`make verify-phase8`, then reran it after both restore fixes on 2026-12-10 and reported the
completion line. The restore fixes are covered by `tests/unit/test_pilot_scripts.py`, and the
real PostgreSQL 16.4 dump/restore drill passes. The report is **not signed off** by
the project owner; the Docker, managed-PITR and real-site WMS items remain `not_run` and block
any claim of production readiness.
