# IMMUNE — Progress

> Living project state, maintained by agents. **Every codebase change must update this
> file in the same turn** (see `AGENTS.md`). Add newest change-log entries at the top.

**Last updated:** 2026-12-16
**Current phase:** Phase 8 implemented and `make verify-phase8` passed as a single target on 2026-12-09 and again post-fix on 2026-12-10; React console (ADR-0038) merged on `main`; AWS deployment infrastructure, Compose AWS overlay, operational deploy/backup scripts and GitHub Actions CD pipeline committed and pushed on `devops/rumesh`; the post-Phase 8 improvement program is locally complete and **G2 owner-signed off on 2026-12-12**, the full **G1 `make verify-improvements` gate passed as a single target**, and B5/E3/E7 remain blocked/deferred, with Docker notification/chaos, managed PITR, real-site WMS and external anchor `not_run`; the primary 412/274/138 cell and 46 FN episodes remain **not** reclassified because the holdout artifacts are absent and the opened holdout must not be reopened; managed PITR, live AWS apply, a real-site WMS shadow period and a release/push remain separate; primary precision and count-efficiency failures plus shift/learning/performance findings remain published; load and Docker notification/WMS-ack chaos remain deferred by the project owner
**Working tree:** Clean after committing and pushing the pre-public cleanup on `dev`.
`.gitignore` adds `.import_linter_cache/` and consolidates local-only `docs/reports/` ignores,
README no longer links unpublished report files, and this file redacts the hosted demo
URL/team identifier and replaces links to ignored local files with inline code. Local Round 2
report deliverables under ignored `docs/reports/`, local walkthrough scripts and generated
artifacts remain local and unpublished. Git author/committer emails in history were rewritten
to noreply identities and the rewritten `main`, `dev` and `devops/rumesh` branches were
force-pushed to origin. No source, test, contract, migration, Compose or CI change. No tag or
release.

## Current status

| Area | State | Notes |
|---|---|---|
| Phase 0 foundation | ✅ Complete | Exit gate verified locally; evidence in `docs/phases/phase-0-report.md` |
| Phase 1 vertical slice | ✅ Complete | Phantom receipt → case/evidence/shadow, Query API/UI, stable replay hash; `docs/phases/phase-1-report.md` |
| Phase 2 event-time twin | ✅ Implemented | Clocks/ticks, watermarks, source health, normalized twin, obligations, corrections, feature windows, recovery store, Query/UI fields; `docs/phases/phase-2-report.md` |
| Phase 2 verification | ✅ Verified | In-memory and PostgreSQL hashes agree; 55 DB tests and empty-database migration check pass; Compose stack healthy; kill fault injection remains follow-up |
| CI workflow | ✅ Defined | GitHub-hosted run pending; `eval`, `eval-perf`, `detection`, `detection-perf`, `triage`, `triage-perf`, `learning`, `learning-perf`, `recovery` and `perf` jobs added; Phase 7 adds `phase7` and `replay` jobs and Make targets; branch protection still to enable |
| AWS CD & IaC | ✅ Ready locally (deploy pending) | Single-EC2 (`t3.medium`/`t3.small`) + Caddy TLS + ECR + S3 backups + SSM Parameter Store + AWS Budgets in `infra/terraform/`, `compose.aws.yaml`, `scripts/aws_*.sh`, `.github/workflows/cd.yml` (OIDC -> ECR -> SSM deploy), `docs/aws-deployment.md` |
| Compose skeleton | ✅ Verified | `immune:phase6` built in 138.8 s; postgres, api, worker, control-writer, simulator and ui healthy; migrate exits at `0017 (head)`. API/UI health, learning status/fitness/memory/checkpoints/audits/report, metrics counters and `audit_chain_ok=true` probes pass. |
| Database invariants | ✅ Verified | **87 DB tests** pass at head `0018`, including the three Phase 7 recovery tests; migration `0017 -> 0018` applied in the Compose PostgreSQL and `make test-db-invariants` passed 87/87; `make migrate-check` passes when `IMMUNE_DATABASE_URL` is set |
| Documentation | ✅ Phase 8 set complete; ADR-0038 added; Round 2 report added (local-only) | ADR-0031..0038, full runbook, threat model, demo script, known limitations, API error catalogue, pilot package, architecture D27–D33, Phase 8 report, `docs/ui-react-plan.md`, and the local, git-ignored five-page `docs/reports/technical-report-round2.pdf` with HTML source and editable `docs/reports/technical-report-round2.docx` (not published). Phase 4–7 sets were signed off 2026-12-08/09; the Phase 8 report awaits owner sign-off. |
| Console redesign | ✅ Implemented — local verification; Docker gate pending | React 19 + Vite + TypeScript SPA in `frontend/` with a Python BFF/static host, allowlisted API proxy, server-side roles/token, CSRF, strict CSP (no `unsafe-inline`), URL-driven filters/run, responsive queue/cards, case evidence, `/plans`, learning, audit and scenarios; ADR-0038. Frontend **28 tests / 9 files**; Python BFF/contract **18**; non-DB **425**; Docker build and `make verify-phase8` not run |
| Phase 4–7 sign-off | ✅ Signed off | Project owner signed the Phase 4, 5 and 6 report/ADR/protocol sets on 2026-12-08 and the Phase 7 report on 2026-12-09; primary precision and count-efficiency failures are published unchanged; the learning holdout remains sealed |
| Phase 3 evaluation spine | ✅ Implemented | SimPy world, sealed `sim_truth`, datasets/manifests, matcher, metrics, ABC baseline, reports, splits and holdout; `docs/phases/phase-3-report.md` |
| Phase 3 verification | ✅ Verified | 205 non-DB tests, 43 eval tests, 63 DB tests, head `0013`, in-memory/PostgreSQL parity, seven-day perf slice; Compose not run |
| Phase 4 detection | ✅ Verified | Innate rules including expiry/shrink signals, `features.v2`, hierarchical baseline, detector zoo, calibration, tournament, hash-addressed baseline/innate artifacts, case persistence, task-context adapter, migrations `0014`/`0015`, Query/UI, reports; `docs/phases/phase-4-report.md` |
| Phase 4 verification | ✅ Verified | 164 unit, 10 property, 34 contract, 9 golden, 25 API, 49 detection, 1 detection-perf, 44 eval, 2 recovery, 2 perf, 69 DB, security clean, head `0015`, demo 0.889/1.000, powered 0.694/0.842, shifted 0.551/0.763; Compose and live read models verified |
| Phase 5 triage/control | ✅ Verified | Case lifecycle, severity/cost, capacity plans, approvals, control-writer saga, audit writer, migration `0016`, Query/UI and equal-budget curve; `docs/phases/phase-5-report.md` |
| Phase 5 verification | ✅ Verified | `make verify-phase5` passed, including **75 DB tests** at head `0016`, 287 non-DB, 34 contract, 44 eval, 30 triage, 4 security and the 5,000-case perf slice. `immune:phase5` Compose is healthy and probes pass; assisted-mode go/no-go is signed in ADR-0022 (GO stub, NO-GO real WMS) |
| Phase 6 learning | ✅ Verified | Outcome-only labels, count/cost fitness, highest-π credit, signature memory, day-boundary checkpoints, shadow gates, promotion/rollback/retirement, stratified audits/IPW, migration `0017`, API/UI, metrics, pre-registered learning protocol and report; `docs/phases/phase-6-report.md` |
| Phase 6 verification | ✅ Verified | `make verify-phase6` passed with **166 unit**, 10 property, 34 contract, 9 golden, 25 API, 33 learning, 2 learning-perf, 30 triage, 44 eval, 2 recovery, 3 perf, **81 DB**, 4 security, secret and dependency scans clean, head `0017`, and the learning report. `immune:phase6` is healthy at `0017`; API/UI/learning/metrics/audit probes pass |
| Phase 7 evaluation at scale | ✅ Verified — signed off | Protocol/campaign configs, campaign runner with spawn pool/resume, two-level bootstrap/design effect/ESS, OOF calibration, pooled gates, holdout guard, recovery migration `0018` + archive/DLQ CLI, replay verification, ADR-0027..0030; evidence in `docs/phases/phase-7-report.md`. Recalibration under committed code `17dd1f1` completed **14/14** (`campaign-7bba300ad99f5c8c`); selected `innate_only`; calibration precision **0.6785** (0.6596–0.6972), recall **0.8475** (0.8292–0.8654); profile-B precision drop **10.61 points** (finding); powered holdout regenerated, rebound and **opened/evaluated once** at protocol `8ba543a9…`; holdout precision **0.665049** (fail), recall **0.856250** (pass), profile-B precision drop **11.68 points** (finding); calibration Brier **pass**, count efficiency **fail** (−33.86%, CI −56.76% to −12.04%), ablation **pass**, learning **exploratory finding**, performance **4,378.983 s** (target missed), recovery/rebuild/DLQ **pass**, reproducibility **pass**; migration `0018`, 87 DB tests and non-DB gate pass; load and Docker notification/WMS-ack chaos deferred by owner; Compose verified |
| Phase 7 verification | ✅ Verified | `make verify-phase7` passes as a single target; **355** non-DB, **87** DB, **195** unit, **29** Phase 7 and **2** chaos tests; mypy **134 files**; `replay_equal=true`; `immune:phase7` healthy at `0018` with API/UI/metrics probes; signed off 2026-12-09 |
| Phase 8 product and pilot readiness | ✅ Implemented — single-target gate passed, owner sign-off pending | Console, Query v1 conformance, deterministic demo player/seed, WMS HTTP adapters + fake WMS, OIDC/RBAC/TLS/secrets, audit anchor, retention/backup/swap, dashboards, ADR-0031..0037, pilot package; migration `0019`; **94 DB**, **416 non-DB**, 12 WMS, 14 pilot, 13 demo, 3 Phase 8 tests; post-fix `make verify-phase8` passed before the Compose demo fixes (rerun pending); the real backup/restore drill passes; post-fix `immune:phase8` builds; Docker Compose demo stack healthy with API/UI/metrics/cases probes; pilot probes, managed PITR and real-site drills `not_run` |
| Phase 8 verification | ✅ Verified — post-fix single target; Compose demo fixes pending gate rerun | Operator reran `make verify-phase8` after the restore fixes; final line `Phase 8 verification complete (Docker, managed PITR and real-site WMS drills are recorded separately).` The earlier `pg_restore` argument bug and newer-client `transaction_timeout` header are fixed, covered by regression tests, and the operator-confirmed `backup_restore` drill passes. The first Compose demo start then exposed root-owned volumes, a control-writer array query bug and a missing worker heartbeat; all are fixed and need a demo/gate rerun. |
| Improvement program Stage 0/A/C | ✅ Implemented locally — primary-cell classification blocked | Governance/decision log, frozen protocol (`5318a2df…`), baseline snapshot, diagnostics CLI (A1/A2/A5), precision bounds + invariants (A3), case-level calibration (A4), holdout readiness + authorization guard (A6), profile script (C1), event-log cursor (C2), obligation deadline heap (C3), 14-day budget (C7). Non-DB **470 passed**; replay equal; evidence under `artifacts/reports/improvements/`. The published 412/274/138 and 46 FN episodes were **not** reclassified: the holdout artifacts are absent and the opened holdout was not reopened. The 120-day reference re-run completed at **2,013.796 s** (600 s target missed → **finding**); external evidence remains `not_run`; decisions 2–10 were recorded on 2026-12-12. |
| Improvement program Stage B/D | ✅ Implemented — B4/D5 negative, B5 blocked | B1 versioned duplicate-family suppression (audit-preserving), B2 gap/recovery test, B3 JSON/HTTP task-context parity, B4 calibration iteration (dedup no effect; task context worsens precision/recall), B5 blocked on the new holdout, D1 faithful triage inputs, D2 equal-minute budgets + ABC-only control, D3 oracle/cost-sensitive portfolio, D4 ABC hybrid, D5 count-efficiency re-run (**−74.11%** vs ABC, 95% CI −80.49% to −66.67%; production policy unchanged). Non-DB **470 passed**; evidence under `artifacts/reports/improvements/`. |
| Improvement program Stage E/F/G | ✅ Local deliverables complete — G1/G2 pass; external `not_run` | E1 powered false-alarm finding; E2 robust-floor note; E3 blocked; E4/E5 learning arms explicitly invalid; E6 eligible-location IPW; E7 deferred. F1/F2/F4/F5 `not_run`; F3 local sinks pass/external WORM `not_run`; F6 post-pilot; F7 metrics/alerts/DR pass; F8 decisions recorded. **G1 full `make verify-improvements` gate passed**; **G2 signed off 2026-12-12**; G3 report published; G4 local release/rollback closed, no commit/push. Evidence under `artifacts/reports/improvements/`; report `docs/improvement-report.md`. |
| Improvement program sign-off | ✅ G1/G2 pass 2026-12-12 | Full `make verify-improvements` passed as a single target; owner accepted the local evidence and published negative findings. B5/E3/E7 remain blocked/deferred; Docker notification/chaos, managed PITR, real-site WMS and external anchor remain `not_run`; no holdout reopened, no push/tag/release. |

**Verification:** Improvement G1 local sign-off run (2026-12-12): Ruff/format clean (**305
files**); mypy **157 files**; import-linter **6/6**; non-DB **472 passed, 95 deselected**;
security **4 passed**; secret scan clean; `pip-audit` no known vulnerabilities; OpenAPI **39=39**;
`replay_equal=true`; 14-day/100-SKU median **26.919 s** against a 60 s budget; diagnostics,
invariants, case-calibration, B4 and D5 re-run. The full **`make verify-improvements` gate passed
as a single target on the host** with the Compose PostgreSQL URL; the operator-confirmed final
line was `Improvement verification complete (Docker, managed PITR, real-site WMS and external
anchor are separate).` DB migrations/invariants, Phase 7/8, replay and the perf budget pass in
that gate; UI, Docker notification/chaos, managed PITR, real-site WMS, external anchor and
load/chaos remain separate or `not_run`. The 120-day reference is **2,013.796 s** (target missed,
`finding`); the primary 412/274/138 and 46 FN classification is **blocked** by missing holdout
artifacts, not inferred. Phase 8: Ruff/format clean (284 files); mypy **151 files**; import-linter
**6/6**; non-DB **416 passed**; DB **94 passed** at head `0019`; UI 9, WMS 12, pilot 14,
demo 13, Phase 8 3; OpenAPI **39=39**; `migrate-check` head `0019`; the operator ran
**`make verify-phase8` as a single target** before the restore fixes and **reran it post-fix on
2026-12-10**, reporting the completion line
`Phase 8 verification complete (Docker, managed PITR and real-site WMS drills are recorded separately).`
The operator also reran `migrate-check` (head `0019`), `test-db-invariants` (**93 passed**
before the new regression test; **94** now), `runbook-drills`,
`phase8-shadow`, `verify-replay` (`replay_equal=true`) and `eval` successfully; runbook
drills pass for DLQ, archive restore, backup/restore, retention dry-run/apply, rebuild, swap,
anchor and SLA.
The operator environment has `pg_dump`; the first backup/restore run failed because
`pilot_restore.sh` passed the target URL as `pg_restore`'s positional dump file instead of
`--dbname`. The script now uses `--dbname` and captures `pg_restore` stderr, with regression
tests (`tests/unit/test_pilot_scripts.py`). A real PostgreSQL 16.4 backup/restore drill passed:
SHA verified, restore into a fresh database, migrations at head, 2 events, audit chain and
anchor **ok**, and equal expected/actual state hash (`make runbook-drills` report
`backup_restore: pass`). A second operator run with a newer host client then hit the PostgreSQL
`transaction_timeout` header; the script tolerates only that header error and fails on any
other restore error. The operator reran `make runbook-drills` and confirmed
`backup_restore: pass` with the expected note. Shadow harness all checks true; secret scan clean;
`pip-audit` no known vulnerabilities.
The Docker Compose demo stack now passes: seed and migrate exit 0; postgres, api, worker,
control-writer, simulator and ui are healthy; `make demo-status` shows four running scenarios
with no errors; API `/healthz`, `/readyz`, UI `/healthz`, `/metrics` and a demo-auth
`/v1/cases` query return 200. The post-fix `immune:phase8` image builds (34/34 steps on
2026-12-10). The first demo starts exposed root-owned volumes, a `list_commands` array bug and
a missing worker heartbeat; all are fixed with regression coverage. Pilot overlay,
`compose-smoke`, managed PITR, real-site WMS and deferred load/Docker chaos remain **not run**;
`make verify-phase8` needs a rerun after these fixes. Phase 7: `make verify-phase7` passed as a single target (`Phase 7 verification complete`) and the operator reran it after the recovery changes; Ruff/format clean; mypy **134 files**; import-linter
**6/6**; **29** phase7 tests and **2** phase7 chaos tests pass; `make verify-replay` exit 0
(`replay_equal=true`, sequential vs 2-worker pool); Alembic offline SQL generation for
`0017 -> 0018` exits 0; smoke campaign completed two
calibration cells with selected arm `innate_only`, pooled precision **0.7619**
(0.5417–0.9536) and recall **1.000**. DB invariants verified: **87 DB tests pass at head
`0018`**, including the three Phase 7 recovery tests and the DLQ/kill drills. Powered holdout prepared: 6 datasets,
320 eligible injection episodes each, 40 per archetype; bound protocol hash
The Phase 7 code is committed at `17dd1f1`; the earlier `4af5a92` calibration and holdout
were superseded before any unseal. The six powered holdout datasets were regenerated with
code `17dd1f1`, the protocol was rebound at
`8ba543a9fd7c0901ffe8e9ef1889fe8470baa3f6b035c5e8e970817e1ee01cd8`, and the campaign
`campaign-7bba300ad99f5c8c` completed. Calibration: precision **0.6785**, recall **0.8475**,
shift precision drop 10.61 points. Holdout: primary precision **0.665049** (0.618932–0.708738)
→ **fail**; recall **0.856250** (0.815625–0.893750) → pass; replication 2031/2032 precision
0.6642/0.6643; profile-B precision **0.548293**, recall **0.786458**, precision drop
**11.68 points** → finding. The non-DB gate, `migrate-check`, 84 DB tests and replay verification pass. Completion
evidence: calibration Brier **pass**; count efficiency **fail** (−33.86%); ablation **pass**
(all adaptive arms worse, none Holm-significant); learning **exploratory finding**; archive/
restore/rebuild **pass** (SHA `3b124ae6…`, rebuild state hash `1cbc0245…`); performance
**4,378.983 s** (72.98 min, target missed); Docker DB-restart passed; DLQ reprocess, `BOUND_EXCEEDED` and the literal
kill drill pass; 50×/100× load and Docker notification/WMS-ack drills are deferred by the
project owner (gate explicitly partial).
Phase 6: `make verify-phase6` passed. Evidence: Ruff/format clean; mypy
**123 files**; import-linter **6/6**; **166** unit, 10 property, 34 contract, 9 golden, 25 API,
33 learning, 2 learning-perf, 30 triage, 44 eval, 2 recovery, 3 perf, **81 DB**, 4 security;
secret scan clean and `pip-audit` no known vulnerabilities; `migrate-check` reached head
`0017 (head)`. The learning perf slice measured 10,000 labels × 20 candidates in **0.014 s** and
the 2,000-resample IPW in **0.291 s**. The demo learning report has protocol hash
`551012732cb4abb5077dcc2ce5255140c7feb171529d8a1b96fba44c0cd60197`, report hash
`42db45e2ee1a4a3f56830e61d6cf3d7862badae2534fc05f24db64595f2cd7b2`, precision 0.889,
recall 1.000 for all three arms, fitness 0.800, IPW recall 0.889 [0.889-0.889], one censored case
and a negative-control fitness 0.750. The first DB run exposed an `AmbiguousParameter` filter bug;
after the `CAST(... AS text)` fix the suite passed **81/81**. **Not run:** Compose and the
learning holdout (still sealed).
Phase 4: Ruff/format clean, mypy 104 files, import-linter 6/6; **256**
non-DB tests, **164** unit, **49** detection, **69** DB tests, 44 eval, 2 recovery, 2 perf,
4 security and the secret/dependency scans pass. `make verify-phase4` passed before the final
follow-up additions; the affected suites were re-run directly (detection 49, DB 69, non-DB
256) and migration head is `0015`. The demo tournament (`eval-demo-a`, dataset
`ds-9a860262e8aa52c3a4b5`) produced injection-only precision 0.889 (0.565–0.980), recall 1.000
(0.676–1.000), 8 TP / 0 FP / 0 FN / 1 unresolved, 11/11 evidence cards, baseline artifact
`de4bd9bacb219b0986d65c2b95deb927fb5c0caecc17a85b5ade98c3e5386a60`, innate artifact
`32121b4204d5ec1c714735f0f41c8cae860f64e878beb81fa1e69b7c79e13ac9` and feature schema
`13b82e857cbbeff2f3268c610dce7ca0cb6887b11733126e7ef8fa42126e008a`. The powered tournament
(`eval-calibration-a`, 240 episodes) produced precision 0.694 (0.639–0.744) and recall 0.842
(0.790–0.882); expiry drift is 30/30 and recurring shrink 24/30. The profile-B shifted run
(`eval-calibration-b`, 240 episodes) produced precision 0.551 (0.497–0.604) and recall 0.763
(0.705–0.812). Both remain `underpowered=true` for the overall 300-episode interval target.
Compose is verified: `immune:phase4` built, seven services healthy, API/UI/metrics probes pass,
and live `/detectors` and `/alarms` return data; detection cases are persisted in PostgreSQL
and visible through `/v1/cases`.
Phase 5 evidence: Ruff/format clean; mypy **112 files**; import-linter **6/6**;
`pytest -m 'not db and not compose'` passed **287 tests** (76 deselected); contract **34**,
eval **44**, triage **30**, security **4** and the secret scan passed. The Phase 5 perf slice
planned **5,000 cases in 0.92 s**. `alembic heads` is `0016 (head)` and offline SQL generation
for the full chain succeeded. The equal-budget curve wrote
`artifacts/reports/triage/eval-demo-a-ds-9a860262e8aa52c3a4b5/curve.{json,md}`: at the 1.0
budget point triage and detection-only both found 46,000 cents, ABC 72,500 and random 20,500,
so the demo is a **negative triage finding**, not a win. The user environment applied
migration `0016`, passed **75 DB tests** (including the six Phase 5 triage tests) and passed
`make verify-phase5`; the final line was `Phase 5 verification complete (Compose is verified
separately).` The `immune:phase5` Compose stack built; postgres/api/worker/control-writer/
simulator/ui are healthy, migrate reports `0016 (head)`, API `/healthz`/`/readyz` and UI
`/healthz` pass, and `/v1/plans`, `/v1/runs/{run_id}/approvals` and
`/v1/runs/{run_id}/audit/verify` return 200. The assisted-mode go/no-go is recorded in
ADR-0022: GO for the deterministic stub, NO-GO for real-WMS writes until Phase 8.
Phase 3 evidence: `uv run ruff check src tests scripts` and `ruff format --check` passed;
`uv run mypy src` passed (89 files); `uv run lint-imports` kept 6/6 contracts;
`uv run pytest -m 'not db and not compose'` passed **205 tests** with 64 deselected
(63 database tests + 1 Compose config); `uv run pytest -m eval` passed **43 tests**;
`uv run pytest -m eval_perf -q -s` passed the seven-day 50-SKU slice (generation 2.65 s,
evaluation 1.47 s, 5,363 events+ticks, 0.275 ms/event); `uv run pytest -m recovery` passed
2 tests; `uv run pytest -m perf` passed 2 tests (Phase 2 workload and the eval slice);
4 security tests passed, the secret scan was clean and `pip-audit` reported no known
vulnerabilities. Against the running PostgreSQL 16 on port 55432:
`uv run pytest -m db tests/integration/db` passed **63 tests**, `scripts/migrate_check.py`
reached head `0013` from an empty database, and the in-memory/PostgreSQL parity run produced
the same action-log hash `9210f89f8577458a2c265ca727824eadc1fd8f1d3e2ee2a36f34ffc21b6439a5`
and state hash `ceabfb19374d3489e8625e08fb9eba0ea85d26ab943c3b0131ba672eff598747`.
The Phase 3 demo produced action-log hash
`3b9d5f92a13036fdd9b203d2c29cfc596f506455fb771c1ffb6f78b105b0b15f`, state hash
`af75a7f33e4d641bd86c103e403d45356848841b1d7c990b3434dfe27d1f8c6b`, dataset manifest hash
`8e2c51ca60637aca3ccad714cb322cd77100fab38c208c9ef465d79879ccf041` and truth hash
`3bde28d6f09819ca173fb7ae26d15b00b89e32aa5c2112dbac8b90b372939a91` (8 injections,
57 episodes, 3 cases). The detection holdout `ds-c879e431951359d8873f` is sealed with
`SEAL.json` and an access log and has no metrics file. `make verify-phase3` and
`make compose-smoke` were not invoked as single targets because the agent shell has no `make`
or Docker CLI. The Compose stack was nevertheless rebuilt with `docker compose up --build --wait`;
all seven services are healthy and the API `/healthz`, `/readyz`, UI `/healthz` and `/metrics`
probes pass.
The 120-day performance result is recorded in the Phase 3 report: 400 SKUs and 172,801 ticks
ran in 534.3 s (8.9 min); the full ~720k-event reference workload is a recorded finding
(~27 min projected).

## Phase overview

| Phase | State |
|---|---|
| 0 — Foundation | ✅ Complete |
| 1 — Vertical slice | ✅ Complete |
| 2 — Twin and time | ✅ Complete | In-memory/PostgreSQL parity, DB invariants and live API verified |
| 3 — Evaluation spine | ✅ Complete — simulator, truth, matcher, metrics, baseline, reports, sealed holdout |
| 4 — Detection | ✅ Verified, signed off 2026-12-08 — innate rules including expiry/shrink signals, features, baseline, zoo, calibration, tournament, hash-addressed artifacts, case persistence, task context, migrations `0014`/`0015`; 69 DB tests and live Compose read models pass |
| 5 — Triage and control | ✅ Verified, signed off 2026-12-08 — case lifecycle, capacity plans, approvals, control saga, audit, shadow mode, migration `0016`; 75 DB tests, `make verify-phase5` and the Compose stack pass |
| 6 — Learning | ✅ Verified, signed off 2026-12-08 — `make verify-phase6`, 81 DB tests at `0017`, `immune:phase6` healthy with learning and audit probes passing |
| 7 — Evaluation at scale | ✅ Verified, signed off 2026-12-09 — protocol, campaign, statistics, OOF calibration, holdout guard, recovery `0018`, replay; powered holdout opened/evaluated once; primary precision **fail**, count efficiency **fail**, shift/learning/performance **finding**, chaos **partial by owner deferral** |
| 8 — Product and pilot readiness | ✅ Implemented locally, owner sign-off pending — [`docs/phases/phase-8-report.md`](docs/phases/phase-8-report.md); `immune:phase8` builds; Docker Compose demo stack and probes healthy; pilot overlay, managed PITR and real-site WMS evidence `not_run` |

## Next

**Program status:** **G1 full gate passed and G2 owner sign-off recorded 2026-12-12.** The local
program is closed; no program decision is pending. Remaining items are blocked or external and
must not be inferred as passes. See [`docs/improvement-report.md`](docs/improvement-report.md) and
[`docs/improvement-governance.md`](docs/improvement-governance.md).

1. Keep the opened detection holdout closed and the learning holdout sealed. B5/E3/E7 remain
   blocked/deferred; do not open a new holdout to fish after the negative B4 result.
2. If the missing published campaign artifacts become available, complete the A1/A5 primary
   classification; otherwise keep it `blocked`. Do not reopen the old holdout.
3. G1 is complete: the full `make verify-improvements` gate passed as a single target with the
   Compose PostgreSQL URL. Docker notification/chaos, managed PITR, real-site WMS, UI and external
   anchor remain separate or `not_run`.
4. Run F1/F2 load and chaos drills when Docker is available; F4 managed PITR when an instance
   exists; F5 real-site WMS shadow when a site exists. Record `pass` or `not_run`.
5. C7 remains a **finding** at 2,013.796 s. C4–C6 are performance backlog; any continuation needs
   a fresh profile of the current build, not blind optimization.
6. B4, D5, E1 and the invalid E4/E5 result remain published negative/invalid findings. Keep B1
   disabled by default, the production triage policy unchanged and the `>+10%` ABC gate.
7. Sign off [`docs/phases/phase-8-report.md`](docs/phases/phase-8-report.md); the local evidence
   is attached. Rerun `make verify-phase8` after the demo fixes when Docker is available.
8. Enable branch protection for the approved checks when the owner has repository access
   (decision 9 approves the check list; the setting is external).
9. Keep F6 post-pilot, the maintenance-window projection swap and the ADR-0037 lot-expiry
   limitation. Real-WMS assisted writes remain NO-GO.
10. Review the React console and run the Docker/Compose demo where Docker and Node are available;
    they were not run in this shell.

## Known limitations

- **Improvement Stage A is partial by data availability:** A1/A2/A3/A4/A5 code and tests are
  implemented, but the published primary 412/274/138 cell and 46 FN episodes were not
  reclassified because the holdout artifacts are absent and the opened holdout must not be
  reopened. Evidence reports the demo calibration cell only. A6 is readiness-only and
  **blocked** on Stage A exit and the signed protocol/access record (decision 2 authorizes it
  in principle); no new holdout was generated or evaluated.
- The 120-day reference performance re-run completed at **2,013.796 s** evaluation plus
  **252.033 s** generation (122,893 events + 172,801 ticks), a **2.17x** improvement over the
  Phase 7 4,378.983 s but still **3.36x** above the 600 s target: published as a **finding**.
  The 14-day/100-SKU median is **18.067 s** against a 60 s budget; action-log/state hashes and
  `replay_equal=true` are unchanged. Phase 7 did not publish the reference action-log hash, so
  a direct Phase 7 hash match is not possible.
- The new diagnostics/calibration reports are additive; no detector, matcher, calibrator,
  triage policy or case-identity behavior was enabled in production. B1 duplicate-family
  suppression is implemented behind a disabled-by-default versioned policy; the demo cell has
  no duplicate-family cases, so B4 shows no precision delta. Full task context is a negative
  finding on the demo (precision 0.636364, recall 0.875).
- **D5 count efficiency is a published failure:** the faithful equal-minute triage arm is
  **−74.11%** vs ABC (95% CI −80.49% to −66.67%) on seeds 42/43/101; the production policy is
  unchanged. Oracle/hybrid results are diagnostics, not claims.
- **B5 is blocked:** no new holdout was generated, bound, unsealed or evaluated. A1/A5
  classification and the signed access record are prerequisites; the opened Phase 7 holdout
  was not read.
- B2's powered phantom-receipt recall and B3's real-site substitution quality are not
  reproduced here; the gap-safety and adapter-parity tests pass.
- **E1:** 7 false alarms / 5,541 legitimate events (1.263 per 1,000; 7 unique keys).
- **E4/E5:** the learning arms are identical by construction and the report is explicitly
  invalid; 8 labels, 1 censored case, 0 duplicate label IDs. No lift is claimed.
- **E6:** eligible-location audit frame is 47 locations vs 9 detected-case locations.
- **F3:** local anchor sinks pass; external WORM is `not_run`. **F7** metrics/alerts and DR
  targets are added; managed PITR is `not_run`. F1/F2/F4/F5 and F6/F8 remain `not_run`/deferred.
- Phase 5 is **fully verified**: migration `0016`, 75 DB tests, `make verify-phase5`, the
  5,000-case perf slice, the equal-budget curve, the `immune:phase5` Compose stack and the
  ADR-0022 assisted-mode go/no-go (GO stub, NO-GO real WMS) all pass.
- Phase 6 is **fully verified**: migration `0017`, `make verify-phase6`, **81 DB tests**, 33
  learning tests, 2 learning-perf tests, secret/dependency scans, the learning report and the
  `immune:phase6` Compose stack all pass. The Compose learning endpoints, metrics and audit
  chain were probed live.
- The Phase 6 demo report is a negative result for learning lift: Phase 6 does not retrain
  detectors, so learning-on/frozen/strong-baseline precision and recall are identical by
  construction. The learning holdout remains sealed; the demo used the calibration split.
- The demo audit frame is derived from detected case geography; the IPW estimator is tested on a
  known population, but production must use the eligible-location frame.
- Checkpoints run in the existing worker process and promote scalar-threshold candidates only.
  ADR-0030 keeps that arrangement for Phase 7 and defers the measured learning-worker
  decision; the online audit scheduler and clonal/V-detector evolution remain research or
  Phase 8 work.
- Phase 7 is **signed off**. Residual limitations: the 50×/100× load and Docker
  notification/WMS-ack drills are deferred/partial; GitHub branch protection is an external
  setting; the primary precision (0.665049) and count-efficiency (−33.86%) failures, the
  profile-B shift finding (11.68 points), the learning exploratory result and the
  reference-workload performance finding (4,378.983 s) remain published unchanged.
- The Phase 7 smoke campaign is a negative primary finding (precision 0.7619 < 0.80) and is
  not gate evidence. The powered holdout was opened/evaluated once; the calibration Brier,
  ablation, recovery/rebuild/DLQ and reproducibility gates pass. Do not reopen the holdout.
- OIDC, TLS, env/file secrets, audit anchoring and the retention/backup/swap procedures are
  implemented and locally tested in Phase 8. Managed PITR and a real-site WMS shadow period are
  `not_run`; real-WMS assisted writes remain **NO-GO** (ADR-0037).
- The Compose control writer uses the deterministic WMS stub by default; the HTTP write adapter
  is available only in the pilot profile and remains NO-GO for real writes. The console is
  read-only, API-driven and complete for the Phase 8 pages.
- Phase 2's literal kill-between-snapshot-and-cursor and `BOUND_EXCEEDED` follow-ups were
  closed in Phase 7 and pass; the remaining recovery evidence gaps are the deferred load/Docker
  chaos drills.
- Cases are promoted on canonical confirmation in the Phase 2 path. Phase 5 adds the full
  lifecycle, cooldown/reopening, suppression and Query `/v1/plans`; the Phase 2 path remains
  the promotion/supersession hook and its golden hashes are unchanged.
- `sim_truth` now holds Phase 3 truth tables and is sealed by grants; the detection holdout
  is generated but intentionally not evaluated in Phase 3.
- Phase 3 cold-chain and expiry truth episodes remain injection-only; Phase 4 adds
  physical/observed expiry and shrink-unit truth parameters plus an observable corrected-expiry
  event and post-shrink count. ADR-0037 defers a full physical/observed lot-expiry ledger to a
  separate truth-contract increment with its own migration and gate.
- Phase 4 detects expiry drift and recurring shrink through observable signals. Phantom-receipt
  recall remains lower under source outages (10/30 powered), and substitution is limited by
  the degraded simulator task context.
- Phase 4 demo metrics are underpowered (one injection per archetype): precision 0.889 and
  recall 1.000 injection-only, with the innate arm selected. The powered run is precision
  0.694 and recall 0.842; shifted is 0.551 and 0.763. The 300-episode overall interval target
  is not met, so the primary interval remains exploratory.
- The substitution rule is active when `--task-context` supplies expected GTINs; without a
  context file the degraded mode is explicit. The event contract remains frozen.
- Phase 4 feature vectors are referenced by content ID and persisted in reports; there is no
  dedicated `twin.feature_vector` table. A production online scheduler must use the same
  finalized-window and candidate contract.
- `make verify-phase4` passed before the last four follow-up changes; the affected suites were
  re-run directly (164 unit, 49 detection, 69 DB, 256 non-DB; head `0015`). Re-run the single
  target for a final combined record.
- Detection cases and evidence persist through `--database-url`; `/v1/cases` and
  `/v1/cases/{id}/evidence` show them after the API image is rebuilt.
- Parquet is written/read through DuckDB in this runtime because pyarrow wheels segfault with
  the sandbox OpenSSL/`hashlib` build; the dataset contract remains Parquet + manifest +
  SHA-256.
- The 120-day 400-SKU/172,801-tick run completes in 8.9 min; the full ~720k-event reference
  workload projects to ~27 min, so the 10-minute target is met for the tick-heavy reduced
  workload but recorded as a finding for the full event volume.
- Archive-backed rebuild beyond `max_correction_replay` and restore drills are Phase 7; Phase 2
  records `BOUND_EXCEEDED` and requires a rebuild rather than replaying unbounded history.
- Feeds without serials populate no `twin.stock_serial` rows; `serial` is optional in the frozen
  envelope.
- GitHub-hosted CI has not been executed from this environment; the local equivalent passed for
  the non-database suites.
- `make verify-phase2` and `make compose-smoke` were not invoked as single targets because the
  agent shell lacks `make` and Docker; their components and the running stack were verified
  directly. The Compose stack is healthy and PostgreSQL DB tests pass.

## Blocked

- The powered detection holdout was **opened and evaluated once** on 2026-12-09 under both
  sign-off roles. A further open requires a new signed access record; no post-unseal tuning is
  permitted.
- The learning holdout remains sealed. The protocol is signed off, but opening it still
  requires a separate decision and a signed access record.
- Real-WMS assisted writes are intentionally disabled by ADR-0022. Phase 8 adds the adapter,
  but a real-WMS GO still requires a real-site shadow period and a superseding ADR.
- Phase 8 is **implemented locally**, but the owner has not signed the report and the
  environment-dependent evidence (Docker Compose/pilot, managed PITR, real-site WMS, 50×/100×
  load and Docker notification/WMS-ack chaos) is `not_run`. Migration `0019` is applied locally;
  its small audit-anchor/projection grant change is recommended in ADR-0034 and needs explicit
  owner sign-off.
- Phase 7 residual: GitHub branch protection is an external setting; the 50×/100× load and
  Docker notification/WMS-ack drills remain deferred/partial. The reference-workload
  performance finding remains published.
- The Phase 4 detection counters stay zero until a detection run is persisted with
  `--database-url`.

## Change log

### 2026-12-16 — Commit and push pre-public cleanup

- Committed the pre-public cleanup (`.gitignore`, `README.md`, `progress.md`) on `dev` with
  message `docs: prepare repository for public release` and pushed `dev` to `origin`.
- The commit preserves the report/script ignore rules, removes links to unpublished local
  reports, redacts the hosted demo URL/team identifier, and keeps `main` at the rewritten
  history (the cleanup is on `dev`; merge to `main` separately before publishing if the
  default branch should include it).
- **Checks:** `git status` clean after push; `scripts/check_secrets.py` clean; security **4
  passed**; docs contract **2 passed**; `git diff --check` clean. No source, test, contract,
  migration, Compose or CI change. No tag or release.

### 2026-12-16 — Pre-public privacy fixes: redaction, dead links and history emails

- Redacted the hosted demo URL and team identifier from recent local progress entries; neither
  value appears in tracked documentation. The ignored local report/script files remain on disk
  and are not published.
- Replaced markdown links in `progress.md` to ignored local-only files (Round 2 report files in
  `docs/reports/` and the local walkthrough script) with inline code paths, so no tracked link
  points at an unpublished file.
- Rewrote git author and committer email identities across all history to GitHub noreply
  addresses, preserving commit messages, dates, merge topology and trees; force-pushed the
  rewritten `main`, `dev` and `devops/rumesh` branches to origin with per-ref leases. Set this
  clone's local `user.email` to the noreply identity so future commits do not reintroduce the
  personal address.
- **Residual caveat:** existing GitHub pull-request refs still retain the old unreachable commit
  objects until GitHub removes those refs/objects; the repository was not made public in this
  turn. The uncommitted cleanup still needs a normal commit by the owner.
- **Checks:** no personal email identities remain in local reachable commits or objects;
  rewritten branch trees match the originals; remote heads match the rewritten commits;
  `python3 scripts/check_secrets.py` clean; `pytest -m security` **4 passed**;
  `git diff --check` clean. No source, test, contract, migration, Compose or CI change.

### 2026-12-16 — Pre-public repository hygiene audit

- Audited tracked files, untracked files and git history before making the repository public.
  No secrets, private keys, cloud tokens or credential files are tracked or present in history;
  `scripts/check_secrets.py` is clean and the 4 security tests pass. `.env` (identical to
  `.env.example`, local demo password only), `artifacts/`, virtualenv, frontend build/deps and
  tool caches are ignored and untracked; no tracked file matches ignore rules.
- Updated `.gitignore`: added `.import_linter_cache/` and consolidated the local-only report
  ignores to `docs/reports/` so the HTML, PDF and editable DOCX deliverables (which contain
  contributor names and the team ID) cannot be accidentally committed.
- Removed the README documentation index links to the local-only Round 2 report files; those
  links would have been broken on GitHub because the files are git-ignored. Historical
  change-log entries remain unchanged.
- **Follow-up before publishing:** review uncommitted `progress.md` entries that mention the
  hosted demo URL/team ID; git commit author emails in history are visible publicly; reports can
  be published later only by explicitly removing the ignore and adding all three files.
- **Checks:** `python3 scripts/check_secrets.py` clean; `pytest -m security` **4 passed**;
  `git check-ignore` confirms `docs/reports/` and `.import_linter_cache/`; `git diff --check`
  clean. No source, test, contract, migration, Compose or CI change.

### 2026-12-16 — Operator Console walkthrough video recorded from hosted demo

- Recorded a **3:30** narrated walkthrough of the hosted console using the demo `operator` login
  (the deployment URL is not recorded in the repo; credentials are not stored in the repo,
  video, subtitles or metadata). The live run `demo-7day-a` was already **Completed**;
  the recording used the real UI without resetting a scenario or mutating data.
- Output under ignored `artifacts/demo-video/`:
  `immune-operator-console-walkthrough.mp4` (1920×1080, 25 fps, H.264 + AAC, **3:29.72**,
  ~24 MB) with an embedded English soft-subtitle track, sidecar `.srt` and `.vtt` (**61 cues**),
  and `thumbnail.png`. Narration and the title/step/end-card overlays were post-produced from the
  local walkthrough script; the narration and annotations reflect the live state actually shown:
  20 open cases, 0 awaiting approval, 6 filtered `phantom_receipt` cases, case `32e47c9a` with
  plan `7479d48e` revision 2, 160 / 180 controller minutes, 20 censored / 0 labelled learning
  cases, verified audit chain and anchor, and four **Completed** scenarios.
- **Checks:** full MP4 decode clean; audio loudness **−16.1 LUFS** (LRA 2.9 LU); final streams
  video + audio + subtitle present; SRT/VTT cue count 61; thumbnail extracted. Generated artifact
  only; no source, test, contract, migration, Compose, CI or tracked documentation change. No
  commit, push, tag or release.

### 2026-12-16 — Website walkthrough demo video script (local)

- Added a local, git-ignored `docs/website-demo-video-script.md`:
  a **3:55** screen-recording script for a first-time operator tour of the console. It covers the
  startup command and URL, Queue KPIs and panels, URL-driven filters, the case page and evidence
  cards, the linked plan and capacity ledger, Plans, Learning, Audit, Scenarios, the run switcher,
  and a read-only safety close. Includes a storyboard, shot directions, on-screen text, a
  480-word teleprompter cut, fallback/accuracy notes and a video description.
- Kept the script local with an added `.gitignore` entry, matching the existing five-minute pitch
  script; it is not linked from the README. Documentation only; no source, test, contract,
  migration, Compose or CI change. No commit, push, tag or release.
- **Checks:** Spoken script **480 words** across eight sections (about 3:25 at 140 wpm; 3:55
  target leaves ~30 seconds for pauses and navigation); teleprompter cut matches section 3
  word-for-word; docs contract tests **2 passed**; ignored-file check confirms the local script
  is git-ignored; whitespace check on the new file clean. No browser recording or live stack
  verification of UI labels in this shell; labels were checked against the React source.

### 2026-12-14 — Round 2 report: cover and footer cleanup

- Removed the `12 December 2026 | v1.0` text and evidence cut-off date from the first-page
  cover of the editable DOCX; the cover now shows the two contributors. Removed the date/version
  from the HTML/PDF cover.
- Removed the `Evidence: docs/phases/phase-7-report.md · docs/known-limitations.md ·
  progress.md` line from every page footer in both the DOCX and the HTML/PDF source. Page
  numbers remain right-aligned on every page.
- Rebuilt `docs/reports/technical-report-round2.docx` and re-rendered
  `docs/reports/technical-report-round2.pdf`. Both remain **5 pages**, A4, with no clipped
  content.
- **Checks:** DOCX converted with LibreOffice 26.8.3 headless **5 pages**; source PDF **5
  pages**; per-page text scan confirms no footer evidence line and no date/version on page 1;
  docs contract tests **2 passed**; `git diff --check` clean. Documentation only; no commit,
  push, tag or release.

### 2026-12-14 — Round 2 technical report: editable Word edition

- Added local, git-ignored `docs/reports/technical-report-round2.docx`:
  a native Word edition of the five-page Round 2 report. It covers the same six sections,
  tables, callouts, metric strip, holdout ledger, five-model snapshot, both figures and all
  15 references; no new measurement or claim was introduced.
- Built with `python-docx` at A4 with 13 mm side margins, Calibri body text and Consolas code
  so the file opens cleanly in Word. The cover and document properties record the team
  identifier and the two contributors. Both figures are 2400 px PNGs.
- Verified by converting the DOCX with LibreOffice 26.8.3 headless: **5 pages**, A4, no clipped
  tables or figures. Reopening with `python-docx` shows **24 top-level tables** (30 including
  nested) and **2 inline images**;
  numeric reconciliation against the HTML found no missing DOCX numbers — the only HTML
  numbers absent are the `0.2`–`0.8` axis labels rasterised inside Figure 2.
- Re-rendered the source PDF from the edited HTML (the Figure 1 label overlap was fixed and
  the cover date/version restored after the team-ID edit) and confirmed it is still **5 pages**
  and A4. Linked the DOCX from the README documentation index.
- **Checks:** PDF page counts **5/5**; DOCX ZIP integrity clean; docs contract tests; numeric
  reconciliation; `git diff --check`. Documentation only; no source, test, contract,
  migration, Compose or CI change.
- **Follow-up:** owner visual review in Microsoft Word. The PDF remains the designed rendering;
  the DOCX is the editable edition.

### 2026-12-12 — Repository cleanup: removed superseded demo documentation

- Removed the tracked demo documentation from GitHub. The README quickstart and
  [`docs/runbook.md`](docs/runbook.md) are the supported reviewer path.
- Updated [`README.md`](README.md), [`docs/adr/0036-scenario-player.md`](docs/adr/0036-scenario-player.md)
  and [`docs/pilot/README.md`](docs/pilot/README.md) so no tracked link points at the removed
  content.
- Superseded local recording notes remain on disk but untracked and ignored; they are not part
  of the repository or GitHub.
- **Checks:** Markdown links checked; docs contract tests **2 passed**; no source, contract,
  migration, Compose or CI change. Committed on `dev` and pushed to `origin/dev`.

### 2026-12-12 — Post-sign-off verification run

- Ran the remaining executable checks after the G1/G2 sign-off:
  - full suite with the Compose database: **566 passed, 1 deselected**;
  - `migrate_check`: **clean, head `0019`**;
  - runbook drills: DLQ, archive restore, projection rebuild/swap, audit anchor, retention dry-run
    and approval SLA **pass**; backup/restore, retention apply, Docker notification/WMS-ack and
    load **not_run** because their URLs, tools or fault injection are absent;
  - 120-day reference revalidation: **2,025.863 s** evaluation + **4.776 s** generation, same
    action-log hash and 6.851 ms/event; 600 s target still missed → **finding**;
  - Docker Phase 7 chaos: database restart **pass**; notification-loss and WMS-ack-loss remain
    `not_run`; gate remains **partial**;
  - Compose stack and API/UI/metrics probes healthy after the DB restart; fake-WMS shadow 4/4
    checks true; demo diagnostics reconciliation exact;
  - frontend `test-ui` after Node/npm access: `npm ci`, lint, typecheck, **28 tests in 9 files**,
    production build, and **18** Python BFF/contract tests — all **pass**.
- Added C7 revalidation evidence under
  `artifacts/reports/improvements/C7/20261212T171301Z/`; updated
  [`docs/performance.md`](docs/performance.md) and the improvement report.
- **Not run:** destructive `compose-smoke` volume teardown, managed PITR, real-site WMS, external
  WORM anchor and the precision/shift/learning holdouts. These remain separate or `not_run`; no
  pass is inferred.
- **Checks:** no source change in this turn; evidence and docs only. No commit, push, tag or
  release.

### 2026-12-12 — Full G1 improvement gate passed

- The operator ran `make verify-improvements` on the host with the Compose PostgreSQL URL. It
  passed as a single target; the final line was:
  `Improvement verification complete (Docker, managed PITR, real-site WMS and external anchor are separate).`
- This closes **G1** (full local gate) alongside the already-recorded **G2** owner sign-off and
  **G4** local release/rollback record. Docker notification/chaos, managed PITR, real-site WMS and
  external anchor remain separate `not_run` evidence and are not inferred.
- Updated [`docs/improvement-report.md`](docs/improvement-report.md) to version 1.2,
  [`docs/improvement-governance.md`](docs/improvement-governance.md) to version 1.2,
  [`docs/improvement-implementation-plan.md`](docs/improvement-implementation-plan.md),
  [`docs/known-limitations.md`](docs/known-limitations.md), [`docs/status-report.md`](docs/status-report.md)
  and the evidence index. Added G1 pass evidence under
  `artifacts/reports/improvements/G1/20261212T150105Z/`.
- **Verification:** full gate includes Ruff/format, mypy, import-linter, non-DB **472 passed**,
  DB migrations/invariants, Phase 7/8, OpenAPI, WMS, security, pilot, demo, diagnostics, B4/D5,
  14-day performance budget and replay. The earlier `migrate-check` failure was only the missing
  `IMMUNE_DATABASE_URL`; the Compose URL resolved it.
- No source, contract, migration, Compose or CI change in this turn. No commit, push, tag or
  release.

### 2026-12-12 — Round 2 technical report

- Added local, git-ignored `docs/reports/technical-report-round2.pdf` and its editable HTML
  source `docs/reports/technical-report-round2.html`: a **5-page** evidence synthesis covering
  problem and validation, solution and architecture (one diagram),
  the immune-system nature lens, prototype and testing, four KPIs with baseline/target/assumption,
  a five-model snapshot, disclosures, team roles, privacy note and references.
- The report uses the published Phase 7 holdout (0.665 precision fail, 0.856 recall pass, 274 TP /
  0 FP / 46 FN / 138 unresolved), the Phase 8 product/safety evidence, the D5/C7/E1 findings and
  the latest local verification counts (472 non-DB, 94 DB at `0019`). It introduces no new
  measurement and does not reopen either holdout. `not_run` items remain `not_run`.
- Linked the PDF from the README documentation index. PDF metadata records the authors; the HTML
  is the editable source. Page count, text extraction and internal numbers were checked against
  the reports and `progress.md`.
- **Checks:** PDF page count **5**; text extraction clean; docs-only, no source, test, contract,
  migration or Compose change; no commit, push or release.
- **Follow-up:** owner visual review; export to DOCX only if the course requires that format.

### 2026-12-12 — Local PostgreSQL helper reports the real startup failure

- `make db-local-up` failed with only `pg_ctl: could not start server`; PostgreSQL had redirected
  its real log into `$PGDATA/log/`, and port `55432` was already listening. Updated
  `scripts/pg_local.sh` to:
  - detect an existing PostgreSQL server on the requested port before starting and fail with a
    clear “use that server or set `IMMUNE_PGPORT`” message;
  - start the throwaway cluster with `logging_collector=off` so the `-l` log contains the actual
    startup error;
  - print the log tail on `pg_ctl` failure or readiness timeout.
- **Checks:** `bash -n scripts/pg_local.sh` clean; new
  `tests/unit/test_pg_local_script.py` **1 passed**; the full `make verify-improvements` gate
  still requires `IMMUNE_DATABASE_URL` and was not rerun in this shell. No commit.
- **Next:** on the host, either use the PostgreSQL already listening on `55432` or choose a free
  port, then export `IMMUNE_DATABASE_URL`/`IMMUNE_TEST_DATABASE_URL`, run `make migrate` and rerun
  `make verify-improvements`.
- **Correction (same day):** the host used the Compose PostgreSQL URL, `make migrate` succeeded and
  the full `make verify-improvements` gate passed; see the G1 pass entry above.

### 2026-12-12 — G2 owner sign-off and local improvement closure

- Recorded the project owner's **G2 sign-off** for the local improvement scope and closed G4 as a
  local release/rollback record. The sign-off covers the local implementation, tests, diagnostics,
  published negative findings and local release notes. At the time it excluded B5/E3/E7 holdout
  claims, the G1 full gate, F1/F2/F4/F5 external drills and F6 post-pilot work; G1 later passed as
  a single target (see the entry above).
- Updated [`docs/improvement-governance.md`](docs/improvement-governance.md) with decision 11 and
  the owner sign-off/closure record; updated [`docs/improvement-report.md`](docs/improvement-report.md)
  to version 1.1; updated [`docs/improvement-implementation-plan.md`](docs/improvement-implementation-plan.md),
  [`docs/known-limitations.md`](docs/known-limitations.md) and
  [`docs/status-report.md`](docs/status-report.md). Added G2/G4 evidence under
  `artifacts/reports/improvements/`.
- **Reasoning for remaining items:** B5/E3 are not opened because B4 is a negative calibration
  result and the stop/go rule forbids fishing on a new holdout; Stage A primary classification is
  blocked by absent campaign artifacts; E7 is deferred because E4/E5 are invalid; F1/F2/F4/F5 are
  external and `not_run`; C4–C6 remain performance backlog after the C7 finding; F6 is post-pilot;
  G1 was completed later the same day. These are recorded as blocked/not_run, not passes.
- **Verification (G1 local sign-off run):** Ruff/format clean (**305 files**); mypy **157 files**;
  import-linter **6/6**; non-DB **472 passed, 95 deselected**; security **4 passed**; secret scan
  clean; `pip-audit` no known vulnerabilities; OpenAPI **39=39**; `replay_equal=true`;
  14-day/100-SKU median **26.919 s** against the 60 s budget; diagnostics, B4 and D5 re-run. DB,
  UI, Docker, managed PITR, real-site WMS, external anchor and load/chaos were **not run**.
- **Full gate attempt:** `make verify-improvements` was run on the host after sign-off. It passed
  lint, format, mypy, import-linter, unit/property/contract/golden/API, diagnostics, invariants,
  triage, learning, detection, eval, Phase 7, Phase 8 (DB test skipped), OpenAPI, WMS, security,
  pilot and demo, then stopped at `scripts/migrate_check.py` because `IMMUNE_DATABASE_URL` was
  unset. This is an environment prerequisite; the full DB gate remains `not_run`.
- The only source change in this turn is the local PostgreSQL helper diagnostic fix recorded
  above; no contract, migration, Compose or CI change. No commit, push, tag or release.

### 2026-12-12 — Stage E/F/G, observability and final report

- **E1:** added `scripts/improvement_e1_false_alarms.py` and ran the legitimate scenario across
  seeds 42/43/101 and profile A/B. **7 false alarms / 5,541 events** (1.263 per 1,000; 7 unique
  keys, not one duplicated case). Published as a finding.
- **E4/E5:** the learning report now computes arm signatures, marks identical arms
  `degenerate=true` and `result_valid=false`, and publishes label diagnostics (8 labels, 7
  confirmed, 1 rejected, 1 censored, 0 duplicate IDs, delay 390–1397 min). No lift is claimed.
- **E6:** the audit frame uses **47 eligible physical locations** instead of the 9 detected-case
  locations; the detected-case frame is retained as a comparison and IPW diagnostics remain.
- **E2/E3/E7:** E2 notes the existing MAD variance floor and defers powered comparison; E3 is
  blocked on a new profile-B holdout; E7 is deferred because E4/E5 are invalid. No holdout was
  opened.
- **F1/F2/F4/F5:** recorded `not_run` because Docker/Compose, managed PostgreSQL and a real WMS
  site are unavailable. **F3:** local file/stdout/webhook anchor sinks and chain verification
  pass; an external WORM/S3 Object Lock sink is `not_run`. **F7:** added unresolved-case age,
  evidence completeness, family alarm rate, source lag, triage value/minute and DR gauges,
  plus alert rules and documented RPO/RTO targets. **F6/F8:** console decision form post-pilot;
  zero-downtime swap deferred; lot-expiry ledger NO-GO now.
- **G1/G3/G4:** added `make verify-improvements` (local checks pass; full DB/Docker/UI matrix
  `not_run`), published [`docs/improvement-report.md`](docs/improvement-report.md), and recorded
  release/rollback notes. G2 owner sign-off was pending at that point; it was signed later the
  same day (see the G2 sign-off entry above). No commit/push/tag.
- Checks: Ruff/format clean (**304 files**); mypy **157 files**; import-linter **6/6**;
  non-DB **470 passed, 96 deselected**; OpenAPI **39=39**; secret scan clean;
  `replay_equal=true`; observability/alert contract tests pass; `git diff --check` clean.
  Evidence for E1–E7, F1–F8 and G1–G4 is under `artifacts/reports/improvements/`.
- **Follow-up:** G2 owner review/sign-off; B5/E3/E7 holdout authorization; F1/F2/F4/F5 external
  environments; A1/A5 primary-cell artifacts. Do not infer a pass for any `not_run` item.
- **Correction (same day):** G2 was signed off and G4 closed later on 2026-12-12; see the
  G2 sign-off entry above. This historical entry is retained for the sequence of events.

### 2026-12-12 — Stage B (precision) and Stage D (triage value)

- **B1 duplicate-family suppression:** added `CaseIdentityPolicy` and
  `configs/policy/case_identity.v1.yaml` (disabled by default), lifecycle merge into one
  primary case with a `DUPLICATE` suppression record and secondary alarm evidence, no history
  deletion. Demo calibration has no duplicate-family cases, so the result is a zero delta.
- **B2 source-outage safety:** added a real `Phase2CaseService` gap/recovery test proving no
  case during a source gap and exactly one case/evidence card after recovery. The powered
  10/30 phantom recall is not reproduced without the campaign artifacts.
- **B3 task-context fidelity:** added JSON/HTTP `TaskContext` parity and explicit degradation
  tests. Full task context lowers demo substitution recall (negative finding); no
  event-contract change.
- **B4 calibration iteration:** added `scripts/improvement_b4_calibration.py` comparing
  baseline, dedup, task context and both. Demo: dedup 0.888889/1.000 (no change), task context
  0.636364/0.875; decision `publish_negative_or_finding`; B5 not authorized by the result.
- **B5:** **blocked**. No new holdout was generated, bound, unsealed or evaluated; A1/A5
  classification and the signed access record are prerequisites. The opened Phase 7 holdout
  was not read.
- **D1 faithful inputs:** `EvaluationCase` now carries optional qty, calibrated probability,
  action minutes and value at risk; `triage_curve` uses them, with `legacy_inputs=True` only
  for the old comparison arm.
- **D2 equal budget:** all arms debit minutes, report spent/unspent and respect the same
  budget; `abc_only` is the explicit control and D5 uses a paired bootstrap over seeds.
- **D3 oracles / D4 hybrid:** added oracle probability/value/duration arms, a deterministic
  cost-sensitive greedy portfolio, and a separately labelled `abc_hybrid` arm with
  `value_from_abc_cents` and episode de-duplication.
- **D5 count efficiency:** seeds 42/43/101 give **−74.11%** vs ABC (95% CI −80.49% to
  −66.67%); gate **fail**, production policy unchanged. Oracle gaps and hybrid values are
  reported as diagnostics. `scripts/improvement_d5_count_efficiency.py` and `make
  improvement-b4`/`improvement-d5` added; `triage-eval` now uses the faithful curve.
- Checks: Ruff/format clean (**304 files**); mypy **157 files**; import-linter **6/6**;
  non-DB **470 passed, 96 deselected**; OpenAPI **39=39**; secret scan clean;
  `replay_equal=true`; `git diff --check` clean. B1/B2/B3/B4/B5/D1–D5 evidence is under
  `artifacts/reports/improvements/`. **Not run:** DB/migrations, UI, Docker/Compose, managed
  PITR, real-site WMS, external anchor, load/chaos. No commit made.
- **Follow-up:** B5 remains blocked on the new holdout and signatures; D5 keeps the current
  policy and publishes the negative result. Do not call this a precision or count-efficiency
  pass.

### 2026-12-12 — Improvement decisions 2–10 recorded; pull `main`

- Recorded decisions 2–10 in [`docs/improvement-governance.md`](docs/improvement-governance.md)
  with the recommended conservative options: new holdout authorized in principle only after
  Stage A exits; console decision form post-pilot; maintenance-window swap and ADR-0037
  lot-expiry limitation retained; external evidence owners assigned with environments pending;
  the `>+10%` ABC gate kept primary with cost-sensitive/oracle results secondary; B1
  deduplication approved behind a versioned, audit-preserving policy; new CI checks and branch
  protection approved; single-engineer sequence with C parallel to A.
- Updated the A6 readiness config (`authorized-pending-stage-a-and-signatures`), the access
  template, the plan status/decision record, known limitations, status report and the
  holdout-readiness test. A6 still generates nothing: it is blocked on A1–A5 classification
  and the signed protocol/access record.
- Pulled `origin/main` by fast-forward (dev was an ancestor). The pull brought the AWS
  deployment/IaC and CD work from `devops/rumesh` (26 files, including
  `infra/terraform/`, `compose.aws.yaml`, `scripts/aws_*.sh`, `.github/workflows/cd.yml` and
  `docs/aws-deployment.md`). The only overlap with local work was `progress.md`; the conflict
  was resolved by keeping both the improvement and AWS entries. Two broken relative
  `.github/workflows/*` links in `docs/aws-deployment.md` were corrected. No merge commit and
  no push.
- Checks: `docs/improvement-governance.md` and the plan Markdown links checked; holdout test
  updated; Ruff/format, mypy, import-linter, non-DB **454 passed**, OpenAPI 39=39, secret scan
  clean and `replay_equal=true` remain the current evidence. No commit made.

### 2026-12-12 — Improvement Stage 0/A + performance lane

- Added the program governance and frozen protocol:
  [`docs/improvement-governance.md`](docs/improvement-governance.md) (role owners, 10-decision
  log, review cadence, no-go rules, branch-protection list) and
  [`docs/improvement-protocol.md`](docs/improvement-protocol.md) (primary denominator,
  unresolved bounds, duplicate policy, new-holdout power analysis, two-iteration limit,
  multiplicity, missing data, stop/go). Protocol SHA-256
  `5318a2df8ccb26ef9b4487587d11d98df0b9b0d0fd99631b09f074bfd8217e59`.
- Added the diagnostic layer (`src/immune/eval/diagnostics.py`,
  `immune-eval diagnostics`): nine-bucket case classification, exact reconciliation,
  duplicate distribution/ceiling, precision sensitivity bounds, FN coverage and per-family
  contribution. Added `src/immune/eval/case_calibration.py` and case-level calibration /
  decision-curve fields in the detection report. Both are evaluation-only and do not tune the
  detector or matcher.
- Added metric invariants and CI: `precision_if_unresolved_fp`, `precision_if_unresolved_tp`,
  `unresolved_rate` (scope, arm and pooled), `tests/unit/test_eval_invariants.py`,
  `tests/unit/test_eval_diagnostics.py`, `tests/unit/test_case_calibration.py`, and
  `make test-eval-diagnostics` / `make test-eval-invariants` + the `eval-diagnostics` CI job.
  The run-end disposition audit reports open/closed and anomalies and auto-closes nothing.
- Added A6 readiness: `configs/eval/improvement_holdout.v1.yaml`,
  `configs/scenarios/improvement_holdout_candidate.yaml`,
  `docs/improvement-holdout-access-template.md`, and an explicit `--authorize-holdout` gate on
  `prepare_holdout`/the CLI. `tests/unit/test_improvement_holdout.py` verifies the readiness
  config and the sealed split. No holdout was generated, opened or scored.
- Performance: `read_events` now slices by append offset (`C2`), and ticks use a lazy
  deadline heap for open obligations (`C3`) with data-gap re-queue, deterministic ties and
  restore rebuilds. Added `scripts/profile_eval.py` (`C1`), a 14-day/100-SKU median-of-three
  budget (`tests/perf/test_improvement_perf_budget.py`, `perf_budget` marker, 60 s budget,
  measured 18.067 s), `make eval-perf-14d`, `make test-perf-budget` and the CI `perf-budget`
  job. Added [`docs/performance.md`](docs/performance.md) with the recipe, target and hash
  rule. Golden/recovery/replay hashes are unchanged (`replay_equal=true`). The 120-day
  reference completed at **2,013.796 s** evaluation + 252.033 s generation (2.17× faster than
  Phase 7, still above 600 s), published as a `finding` in `artifacts/reports/improvements/C7/`.
- Evidence: `artifacts/reports/improvements/` for P0.1–P0.3, A1–A6, C1–C3 and C7, plus the demo
  diagnostics reports. A1/A5 are `finding` because the primary cell is not reproducible from
  this workspace; A6 is `blocked`; C7 is a `finding` (2,013.796 s, target missed).
- Checks: Ruff/format clean (**304 files**); mypy **157 files**; import-linter **6/6**;
  non-DB **470 passed, 96 deselected**; target diagnostics **12 passed**; invariants
  **5 passed**; event/perf code **17 passed**; phase7 campaign/holdout **15 passed**;
  OpenAPI **39=39**; secret scan clean; `replay_equal=true`; `git diff --check` clean.
  **Not run:** DB/migrations (no PostgreSQL), UI (no Node), Docker/Compose, managed PITR,
  real-site WMS, external anchor and load/chaos. `make` is not
  installed, so equivalent `uv` commands were run directly. No commit made.
- **Follow-up:** decisions 2–10 were recorded on 2026-12-12; complete A1/A5 from published
  campaign artifacts or a new authorized holdout after Stage A exits; sign the protocol and
  Stage A reviews. C7 is a published finding. Do not tune on the opened detection holdout.

### 2026-12-12 — Post-Phase 8 improvement implementation plan

- Added [`docs/improvement-implementation-plan.md`](docs/improvement-implementation-plan.md):
  a stage-gated execution plan for the post-Phase 8 program. It contains
  **45 work packages** across program setup (P0), measurement integrity (A), precision
  remediation (B), performance (C), triage value (D), shift/learning (E), operations/product
  (F) and verification/release (G).
- Each work package records priority, relative effort, dependencies, owner role, tasks, areas,
  verification commands, acceptance criteria and an evidence path. The plan adds:
  - a frozen remediation protocol before tuning;
  - a new pre-registered holdout requirement for precision/shift claims;
  - metric invariants that keep unresolved cases in the denominator and prevent closure from
    creating true positives;
  - a performance lane that fixes the identified quadratic paths (event-log cursor, deadline
    heap, pending/promotion indexes, state-hash cache, incremental features) and a 14-day CI
    budget;
  - faithful triage inputs, equal-budget accounting, ABC-only and oracle controls;
  - non-degenerate learning arms and eligible-location IPW;
  - load/chaos, external anchor, managed PITR, real-site WMS shadow, console decision-form
    safety, observability/DR and the lot-expiry/zero-downtime decision gates;
  - a full verification matrix, owner decisions, risks and a deferred backlog.
- Linked the implementation plan from the README documentation index; it is the single source of
  execution sequencing.
- **Checks:** documentation-only; no source, test, contract, migration or Compose file changed.
  `git diff --check` clean; docs contract tests **2 passed**; Markdown links and final newlines
  checked. No commit made.
- **Follow-up:** owner decision 1 (approve the plan and assign owners) and decisions 2–10 in the
  implementation plan §10. Start with P0.1–P0.3, then Stage A; do not tune on the opened
  detection holdout.

### 2026-12-12 — AWS deployment readiness and GitHub Actions CD pipeline

- Fixed `ops/pilot/Caddyfile` CSP header to match the React SPA BFF (`font-src 'self' data:` and no `'unsafe-inline'`), added OCI metadata labels to `Dockerfile`, excluded `infra/` from `.dockerignore`, and ignored Terraform local state/cache and generated edge auth Caddy snippets in `.gitignore`.
- Added AWS single-instance Compose overlay (`compose.aws.yaml`), edge reverse proxy config (`ops/aws/Caddyfile`, `ops/aws/conf.d/00-default.caddy`), and `.env.aws.example`. The edge config secures public demo deployments with optional Caddy Basic Auth and blocks direct public `/v1/*` and `/metrics` access when `IMMUNE_AUTH_MODE=demo`.
- Added Terraform Infrastructure as Code (`infra/terraform/`) sized for 1 month inside $100 AWS credits (~$33–$36/mo on `t3.medium`, ~$18–$20/mo on `t3.small`): VPC with public subnet (no NAT gateway), security group (`80`/`443` only, keyless SSM Session Manager), encrypted 30 GB `gp3` EBS + swap, ECR repository with lifecycle pruning, versioned/encrypted S3 backup bucket, SSM Parameter Store generated secrets, EC2 + GitHub Actions OIDC IAM roles, and AWS Budgets alerts.
- Added `scripts/aws_deploy.sh`, `scripts/aws_backup.sh`, and `scripts/aws_restore.sh` for SSM config sync, ECR pull, pre-deploy S3 `pg_dump`, Alembic migration, post-deploy health probes (`/healthz`, `/readyz`, `/metrics`), and S3 restore.
- Added `.github/workflows/cd.yml` (triggered after `CI` succeeds on `main` push, plus `workflow_dispatch` rollback support) and `docs/aws-deployment.md` (with `t3.medium` vs `t3.small` sizing analysis and full step-by-step AWS deployment guide).
- Added `explain.md` to `.gitignore` and allowed `ref:refs/heads/devops/*` in `infra/terraform/iam.tf` OIDC trust policy so manual `workflow_dispatch` deploys can be tested from `devops/rumesh` before merging to `main`.
- Checks: `python3 scripts/check_secrets.py` clean; `bash -n scripts/aws_deploy.sh scripts/aws_backup.sh scripts/aws_restore.sh` pass; YAML parse of `compose.aws.yaml` and `.github/workflows/cd.yml` pass; `terraform -chdir=infra/terraform fmt -check -recursive` pass.
- **Not run:** `terraform init`/`validate` (sandbox has no network for provider registry), Docker build/`compose config` (Docker daemon is not running locally), and Python/Node test suites (`uv`/`.venv`/`node_modules` not installed in local shell). Committed and pushed to `devops/rumesh`.

### 2026-12-11 — React console browser smoke and responsive hardening

- Ran the production bundle in Chromium through the Python BFF with intercepted Query
  responses. The queue, case, audit and mobile queue rendered without console or page errors,
  made no external requests, and the 390 px queue had no page-level horizontal overflow.
- Browser smoke exposed a CSP gap: Vite inlines a small font subset as a `data:font/woff2`
  URI, which `font-src 'self'` blocked. The BFF policy now allows `font-src 'self' data:`;
  no external origin is permitted.
- Responsive fixes: `Card` gains `min-w-0` so secondary panels cannot force the page wider
  than the viewport; mobile navigation wraps instead of clipping Scenarios; data tables enforce
  a minimum width inside their scroll region and show a visible “Scroll horizontally” hint;
  source count grammar is singular/plural-correct.
- The queue watermark KPI now falls back to the maximum source lag when run metrics are
  degraded.
- Checks: frontend lint/typecheck clean; **28 tests in 9 files** pass; production build
  succeeds; Python BFF/contract **18** pass; Ruff/format clean (**287 files**); mypy
  **154 files**; import-linter **6/6**; OpenAPI **39=39**; secret scan clean. Full non-DB
  suite after the browser fixes: **425 passed, 95 deselected**.
- **Not run:** Docker build/Compose and `make verify-phase8` (no Docker); `make` itself is not
  installed in this shell. No commit made.

### 2026-12-10 — React operator console (ADR-0038)

- Replaced the stdlib rendered console with a React 19 + Vite + TypeScript + Tailwind SPA in
  `frontend/`. Pages: queue (KPIs, URL filters, responsive table/cards, approvals, source
  health, plans, alarms), case detail with evidence disclosures, `/plans` index and
  plan/capacity, learning, audit, scenarios, NotFound and route errors. TanStack Query handles
  loading/retry/invalidation and per-section degradation; run and filter state are URL-driven;
  theme toggle and copy controls are client-side.
- Added the Python BFF/static host (`src/immune/ui/server.py`, `contract.py`, `client.py`):
  regex-allowlisted Query/demo proxy, server-side viewer/admin role and bearer token, CSRF
  header on demo mutations, idempotency forwarding, SPA deep-link fallback, hashed asset
  caching and `no-store` HTML/API. CSP is `default-src 'none'; script-src 'self';
  style-src 'self'; font-src 'self' data:; connect-src 'self'; ...` with no `unsafe-inline`. The
  browser still receives no API token or approver identity, and no decision form was added.
- `app.py`/`placeholder.py` are compatibility entry points; `API_CALLS`/`SCHEMA_FIELDS` moved
  to `contract.py` and expanded to lock every field the React pages read.
- Build/CI: the Docker multi-stage build uses Node 22.24 and copies only `dist` into the
  runtime image; the CI `ui` job installs Node and runs `npm ci`; the Makefile gains
  `ui-install`, `ui-lint`, `ui-typecheck`, `ui-test-frontend`, `ui-build` and
  `test-ui-python`, and `test-ui` runs the full frontend + BFF suite. The secret scan skips
  `node_modules`.
- Docs: ADR-0038; ADR-0031 marked runtime-superseded; architecture D27/§11.6, README, threat
  model T19, pilot security, demo script and both UI plans updated.
- Verified: frontend **28 tests in 9 files**; lint/typecheck clean; production build (initial
  **515 KB / 152 KB gzip** plus route chunks); Python BFF/contract **18 passed**; phase-8 e2e
  **2 passed**; non-DB suite **425 passed, 95 deselected**; Ruff/format clean (**287 files**);
  mypy **154 files**; import-linter **6/6**; OpenAPI **39=39**; secret scan clean; live BFF
  probes for `/healthz`, `/`, SPA fallback, `/ui-api/session`, CSP/no-store and upstream 503.
- **Not run:** Docker build/Compose and `make verify-phase8` (no Docker in this shell); `make`
  itself is not installed, so the equivalent npm/pytest commands were run directly. No commit
  made.

### 2026-12-10 — Operator console redesign implementation plan

- Added [`docs/ui-redesign-plan.md`](docs/ui-redesign-plan.md): current-state audit, design
  direction and tokens (with measured WCAG contrast), application shell and information
  architecture, page specifications for the queue, case, plans, learning, audit, scenarios and
  error states, component inventory, module/CSP/loader architecture, accessibility and test
  strategy, U0–U5 work breakdown, risks and definition of done.
- The plan preserves ADR-0031: stdlib server-rendered, API-only, read-only, no JavaScript and
  no external assets. It proposes an additive `/plans` index, a versioned
  `/static/console.css` with `style-src 'self'` (no `unsafe-inline`), concurrent page loaders
  with explicit degraded sections, and expanded `SCHEMA_FIELDS`.
- Baseline before the docs change: the `test-ui` file set
  (`tests/unit/test_ui.py` + `tests/integration/contract/test_ui_contract.py`) passed **9
  tests** via `uv run pytest`. `make` is not installed in this agent shell, so `make test-ui`
  itself was not run. No source, test, contract, migration, Compose or CI file changed; no
  commit made.
- **Not run:** implementation checks. This turn adds a plan only; U0–U5 remain unimplemented.

### 2026-12-10 — Compose config test enables the ops profile

- CI `make test-compose-config` failed because `tests/integration/test_compose_config.py`
  ran plain `docker compose config`; `maintenance` is behind the `ops` profile and therefore
  absent from that model. The test now runs `docker compose --profile ops config`.
- Local run skips because the agent shell has no Docker CLI; Ruff/format remain clean
  (**284 files**). Operator/CI rerun pending.
- **No runtime code change**; no commit made.

### 2026-12-10 — Docker Compose demo stack healthy

- `make demo-up` after the fixes completed: image rebuilt **34/34** in 39.2 s; `migrate` and
  `seed` exited 0; postgres, api, worker, control-writer, simulator and ui are healthy.
- `make demo-status` lists four running scenarios (`demo-7day-a`, `demo-7day-b`,
  `demo-7day-chaos`, `demo-legitimate`) with `last_error: null`.
- Probes from the host: API `/healthz` 200, `/readyz` 200, UI `/healthz` 200, `/metrics` 200
  with `immune_*`, and `/v1/cases?run_id=demo-7day-a` with `X-Immune-Demo-Role: viewer` 200
  (3 cases).
- Still `not_run`: pilot overlay/probes, `compose-smoke`, Docker notification/WMS-ack drills,
  managed PITR, real-site WMS, 50×/100× load and branch protection. `make verify-phase8` needs
  a rerun after the demo fixes.
- **No code change in this turn**; no commit made.

### 2026-12-10 — Worker heartbeat thread for Compose health

- The demo worker processed events but stayed `unhealthy`: `run_live_worker` blocks, so the
  heartbeat loop in `workers/main.py` was never reached. The process now starts a daemon
  heartbeat thread for the selected role before entering the role loop.
- Added `tests/unit/test_worker_heartbeat.py`, which checks that the heartbeat file is written
  while the loop runs.
- Checks: heartbeat test **1 passed**; non-DB suite **416 passed**, 95 deselected; Ruff/format
  clean (**284 files**); mypy **151 files**; DB suite **94 passed**.
- Demo startup and `make verify-phase8` still need a rerun after the volume, query and
  heartbeat fixes. **No commit made.**

### 2026-12-10 — Fix Compose demo startup: volume ownership and control-writer query

- The first `make demo-up` built the image but `seed` exited 1 with
  `PermissionError: /demo-data/datasets`. Named volumes are created root-owned; the image now
  creates `/demo-data`, `/tmp/immune` and `/archive` and chowns them to `immune:immune`
  (uid/gid 10001) before dropping privileges.
- The control-writer was restarting on `psycopg.errors.AmbiguousParameter` from
  `list_commands`: `:states` was used without a type. The query now casts `:states` to
  `text[]`. Added DB regression test `test_control_command_list_filters_states` covering the
  unfiltered, matching and non-matching paths.
- Checks: full DB suite **94 passed** at head `0019`; Phase 5 DB tests **7 passed**; targeted
test **1 passed**; Ruff/format clean (**283 files**); mypy **151 files**.
- The existing demo/state/archive volumes are still root-owned. Remove them (or run
  `docker compose down -v`) before the rerun; the PostgreSQL volume can be kept. Demo startup
  and the demo probes remain **pending verification**, and `make verify-phase8` needs a rerun
  after these code changes.
- **No commit made.**

### 2026-12-10 — `immune:phase8` image builds

- Operator ran `docker build -t immune:phase8 .`; the build finished successfully (20/20
  steps, cached layers, image `immune:phase8`).
- This records the image build only. Compose demo/pilot startup and probes, managed PITR,
  real-site WMS shadow, load/chaos drills and branch protection remain `not_run` or external.
- `docs/phases/phase-8-report.md` is updated to version 1.4 with the build evidence.
- **No code change in this turn**; no commit made.

### 2026-12-10 — Post-fix `make verify-phase8` passes as a single target

- The operator reran `make verify-phase8` after the restore fixes and reported the final line
  `Phase 8 verification complete (Docker, managed PITR and real-site WMS drills are recorded separately).`
- This supersedes the pre-fix single-target record. The gate now includes the `--dbname`
  restore fix, the narrow `transaction_timeout` tolerance, **3** script regression tests and
  the **415** non-DB tests, plus the operator-confirmed `backup_restore: pass`.
- `docs/phases/phase-8-report.md` is updated to version 1.3 and records the post-fix gate.
- Still separate and `not_run`: Docker Compose demo/pilot probes and the `immune:phase8` image
  build, managed PITR, real-site WMS shadow, and the owner-deferred 50×/100× load and Docker
  notification/WMS-ack drills. Branch protection and owner sign-off remain external/pending.
- **No code change in this turn**; no commit made.

### 2026-12-10 — Operator confirms `backup_restore: pass` with the newer client

- The operator reran `make runbook-drills` on the Fedora host (PostgreSQL 17+/18 client,
  PostgreSQL 16.4 database). `backup_restore` reported **pass** with
  `restore note: ignored 1 transaction_timeout header error(s) from a newer pg_dump`.
- Verified in the operator report: SHA-256 checked, `events=2`, `audit_chain_ok=true`,
  `anchor_status=ok`, and expected/actual state hash equal
  (`a4215e03…e784`). All other drills remain pass; Docker notification/WMS-ack and load remain
  `not_run` by owner deferral.
- Remaining gate step: rerun `make verify-phase8` to fold the restore fix, the new regression
  tests and the **415** non-DB tests into one single-target record. Expected final line:
  `Phase 8 verification complete (Docker, managed PITR and real-site WMS drills are recorded separately).`
- **No code change in this turn**; no commit made.

### 2026-12-10 — Tolerate only the newer-`pg_dump` `transaction_timeout` header

- The operator's second drill reached `pg_restore` but failed on
  `SET transaction_timeout = 0;`: the host client is PostgreSQL 17+/18 while the database is
  16.4. PostgreSQL does not support loading a newer-client dump into an older server.
- `scripts/pilot_restore.sh` now captures `pg_restore` stderr and ignores only the case where
  every reported error is `unrecognized configuration parameter "transaction_timeout"`; any
  other error fails the drill. It no longer uses `--exit-on-error`, because that aborts before
  the rest of the dump is restored. Full verification still has to pass.
- Added matching-client guidance to `docs/pilot/backup-restore.md` and `docs/runbook.md`: use
  the `postgres:16.4-alpine` clients where possible.
- Regression tests now cover all three paths: URL passed via `--dbname`, timeout header
  tolerated, and any other `pg_restore` error rejected. Script tests **3 passed**; non-DB suite
  **415 passed**, 94 deselected; Ruff/format clean (**283 files**); mypy **151 files**.
- A real drill with PostgreSQL 16.4 clients still passes (`backup_restore: pass`, audit chain
  and anchor ok, expected/actual state hash equal). The tolerance path was also exercised
  end-to-end with a simulated PostgreSQL 17+ header on top of the real restore: the drill
  reported `backup_restore: pass` with the expected `restore note`.
- The final `make verify-phase8` rerun is still recommended. **No commit made.**

### 2026-12-10 — README architecture section added

- Expanded `README.md` with a condensed normative architecture map: design goals and sizing
  assumptions, the evidence/decision/control/learning planes and control boundary, deployables,
  the seven core ports and module-specific adapters, aggregates and storage, the event contract
  and trust boundaries,
  event-time ordering/finalization/corrections/recovery, and the determinism rules.
- Documented the detection pipeline (innate rules, hierarchical empirical-Bayes residuals,
  tournament and calibration), case identity/lifecycle, cost/benefit triage, the action ladder,
  the control-writer saga and approval binding, learning labels/audits/IPW/checkpoints, the
  simulator truth boundary, evaluation splits/matcher/statistics, runtime profiles, performance
  targets and failure behavior.
- Added a key-decision table and linked the complete D1–D33 table in
  `docs/architecture.md` plus the ADR index. The README distinguishes architecture targets from
  implemented evidence: Phase 7 selected `innate_only`, adaptive families are disabled,
  V-detector/clonal work is research, the measured reference workload remains **4,378.983 s**, and
  real-WMS assisted writes remain **NO-GO**.
- **Checks:** documentation-only; all local links present; heading anchors valid; code fences
  balanced; table column counts consistent; `git diff --check` clean; docs contract tests
  **2 passed**. No code, migration, contract or test change and no gate check claimed.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-10 — README rewritten for onboarding, setup and operation

- Rewrote `README.md` around what IMMUNE is, how the evidence/decision/control/learning planes
  fit together, the demo service topology, event-time determinism and the database-enforced
  safety model.
- Documented the Docker quickstart in startup order: PostgreSQL, `migrate` to head `0019`,
  `seed` of the four 7-day scenarios, API readiness, worker/control-writer/simulator and UI;
  added health probes, demo roles, scenario control, reset/stop semantics and rebuild guidance.
- Added the local `uv` workflow, DB-backed checks, pilot overlay, configuration reference,
  repository layout, test and phase-gate matrix, published Phase 7 results and limitations, and
  a troubleshooting table; grouped the documentation and phase-report links.
- The README does not claim Docker/pilot, managed-PITR or real-site WMS evidence; those Phase 8
  items remain `not_run` in this environment.
- **Checks:** documentation-only; local Markdown links and heading anchors checked, code fences
  balanced, table column counts consistent, `git diff --check` clean. No code, migration,
  contract or test change and no gate check claimed.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-10 — Real backup/restore drill passes after restore fix

- Ran the full local drill with PostgreSQL 16.4 `pg_dump`/`pg_restore` against the local
  PostgreSQL on `127.0.0.1:55432`. The drill dropped/recreated `immune_restore`, wrote a
  custom-format dump, restored it with `--dbname`/`--exit-on-error`, applied migrations and
  verified the restore.
- Result: `backup_restore: pass` — SHA-256 verified, `events=2`, `audit_chain_ok=true`,
  `anchor_status=ok`, `audit_anchor_ok=true`, and expected/actual state hash equal
  (`0627d7be…7928`). The other drills (DLQ, archive restore, retention, rebuild, swap, anchor,
  SLA) remain pass; Docker/managed/load remain `not_run`.
- Evidence: `artifacts/reports/phase8/runbook_drills.json` and the backup at
  `artifacts/drills/backups/20261209T183816Z`.
- Checks: new script regression test **1 passed**; non-DB suite **413 passed**, 94 deselected;
  Ruff/format clean (**283 files**); mypy **151 files**; `bash -n` clean.
- A final `make verify-phase8` single-target rerun is recommended; the previous single-target
  pass predates the restore fix and the new test.
- **No commit made.**

### 2026-12-10 — Fix `pilot_restore.sh` URL handling; add regression test

- Operator's first full backup/restore drill reached `backup_restore: fail` with
  `pg_restore: error: too many command-line arguments`: the restore script passed the target
  URL as a positional argument, which `pg_restore` treats as the dump filename. It now uses
  `--dbname "$PG_TARGET"` and `--exit-on-error`.
- Added `tests/unit/test_pilot_scripts.py`, which stubs `pg_restore`/`uv` and asserts the URL
  is passed through `--dbname`, the dump stays last, and `--clean`/`--if-exists`/
  `--exit-on-error` are present. This is a script-contract test only; it does not replace the
  real restore drill.
- Checks: new test **1 passed**; non-DB suite **413 passed**, 94 deselected; Ruff check clean;
  format check clean (**283 files**); mypy **151 files**; `bash -n` clean.
- **Not yet rerun:** the real `make runbook-drills` backup/restore drill and
  `make verify-phase8`; both need the operator environment with `pg_dump`/`pg_restore`.
- **No commit made.**

### 2026-12-09 — `make verify-phase8` passes as a single target

- The operator ran `make verify-phase8` in the host shell. It completed with the final line
  `Phase 8 verification complete (Docker, managed PITR and real-site WMS drills are recorded separately).`
- This is the single-target Phase 8 gate evidence. It covers lint/format, mypy,
  import-linter, unit/property/contract/golden/API/UI/WMS/pilot/demo/Phase 8 tests, detection/
  triage/learning/eval/recovery/perf suites, DB invariants, security, OpenAPI conformance,
  runbook drills, the demo evaluation and replay equality.
- Still separate and `not_run`: Docker Compose demo/pilot probes and the `immune:phase8` image
  build, managed PITR, real-site WMS shadow period, 50×/100× load and Docker notification/
  WMS-ack drills (owner deferral), and branch protection. Owner sign-off of the Phase 8 report
  is pending.
- **No code change in this turn**; no commit made.

### 2026-12-09 — Operator reran the Phase 8 local gate components

- Operator environment (Fedora, Docker and `pg_dump` available) reran the Phase 8 evidence:
  `make migrate-check` reached head `0019`; `make test-db-invariants` passed **93/93**;
  `make runbook-drills` passed DLQ replay, archive restore, retention dry-run/apply,
  projection rebuild/swap, audit anchor verify and approval SLA. `backup_restore` is
  `not_run` only because `IMMUNE_RESTORE_DATABASE_URL` was not set; the earlier "client tools
  absent" note applied to the implementation shell, not this environment.
- `make phase8-shadow` reported all four checks true; `make verify-replay` reported
  `replay_equal=true`; `make eval` wrote the demo report. The demo report is demo evidence
  only and does not change the Phase 7 signed findings.
- Remaining local work: set the restore URL and run `scripts/pilot_restore.sh`; then Docker
  demo/pilot probes, managed PITR, real-site WMS shadow, branch protection and owner sign-off.
  `make verify-phase8` has since passed as a single target.
- **No code change in this turn**; no commit made.

### 2026-12-09 — Phase 8 product and pilot readiness implemented and locally verified

- **Query/UI:** opaque cursor pagination on every collection (plans, approvals, commands,
  alarms, learning, audit), family-filtered alarms before paging, 422 malformed cursors, RFC
  7807 across the failure matrix, an audit list endpoint and anchor-aware audit verify. Added
  `scripts/check_openapi.py` (39 documented = 39 app operations), the UI contract/accessibility
  tests and the complete read-only console (`src/immune/ui/app.py`): queue, case/evidence,
  plan/capacity, learning/fitness, audit and scenarios, with empty/error/unavailable states.
- **Demo:** deterministic 7-day profile A/B/chaos plus legitimate control, seed manifests,
  scenario state machine and player, demo-only admin API with idempotency/CSRF/audit, Compose
  `seed`/`simulator`/`maintenance` services and shared state/data volumes.
- **WMS:** HTTP task-context and write adapters with credentials, stable external idempotency,
  query-before-retry and degraded mode; deterministic fake WMS covering success, timeout, lost
  acknowledgement, duplicate, 5xx, 409, 401 and malformed responses; assisted shadow harness.
- **Security:** generic OIDC RS256/ES256, RBAC claim mapping, demo-header refusal in OIDC mode,
  env/file secret providers with fail-closed pilot startup, TLS proxy profile, HSTS/CSP/security
  headers, append-only `audit.anchor` ledger and `immune-maintenance audit-anchor*`.
- **Operations:** migration `0019` (anchor ledger, projection pointer, new drill types),
  retention scheduler, local backup/restore scripts, PITR guidance, DLQ/rebuild/swap CLIs,
  Prometheus rules and Grafana dashboard with metric-name validation, and the local runbook
  drills.
- **Docs:** ADR-0031..0037, full runbook, Phase 8 threat model, demo script, known limitations,
  API error catalogue, pilot package (deployment/security/backup/assisted-mode/Kubernetes),
  architecture §11.6 and D27–D33, README/status/implementation-plan links and
  `docs/phases/phase-8-report.md`.
- **Checks:** Ruff/format clean (282 files); mypy **151 files**; import-linter **6/6**;
  non-DB **412 passed**; DB **93 passed** at head `0019`; UI 9, WMS 12, pilot 14, demo 13,
  Phase 8 3; OpenAPI 39=39; `migrate-check` head `0019`; runbook drills pass for DLQ, archive
  restore, retention dry-run/apply, rebuild, swap, anchor and SLA (backup `not_run` because
  `pg_dump` is absent); shadow harness all checks true; `immune.eval demo` wrote its report;
  `verify_replay` `replay_equal=true`; secret scan clean; `pip-audit` no known vulnerabilities.
- **Not run:** Docker Compose demo/pilot and `immune:phase8` build (no Docker in the agent
  shell), managed PostgreSQL PITR (no instance), real-site WMS shadow period (no site),
  50×/100× load and Docker notification/WMS-ack drills (owner deferral), branch protection.
  These are recorded `not_run` in the Phase 8 report and never become a pass.
- **No commit made** (no explicit commit request; AGENTS.md rule). Owner sign-off of the Phase 8
  report is pending.

### 2026-12-09 — Phase 8 implementation plan published

- Added `docs/phases/phase-8-product-and-pilot-readiness.md`: a complete, exit-gated plan for
  the operator console, Query API finalization, scenario player, turnkey demo, real-WMS
  adapters, OIDC/TLS/secrets, audit anchoring, retention/backup/projection-swap operations,
  dashboards, runbook drills, pilot package and final verification.
- The plan carries the Phase 7 findings unchanged: primary holdout precision **0.665049**
  (fail), count efficiency **−33.86%** (fail), profile-B shift **11.68 points** (finding),
  learning **exploratory**, performance **4,378.983 s** (finding) and stress/chaos **partial**
  by owner deferral. It does not reopen either holdout, change the frozen event contract or
  enable real-WMS writes.
- Added the plan link to `README.md`, `docs/implementation-plan.md`,
  `docs/status-report.md`, `docs/runbook.md` and `docs/phases/phase-7-report.md`; updated the
  status snapshot, Phase 8 status and the current `Next`/`Blocked` lists.
- **Checks:** documentation-only; `git diff --check` clean. No code, migration, contract or
  test change. No database, Compose or Phase 8 gate check is claimed.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-09 — Phase 7 signed off and committed

- Project owner reran `make verify-phase7` after the recovery-drill changes and reported the
  completion line. Signed off `docs/phases/phase-7-report.md` the same day.
- **Decision: continue** with the innate-only detection pipeline. The primary precision
  failure (0.665049) and count-efficiency failure (−33.86%) remain published unchanged and
  are carried as remediation items; the V-detector and clonal-evolution spikes stay optional
  and `not_run`; the learning holdout remains sealed.
- **Gate outcome:** precision **fail**, count efficiency **fail**, recall/latency/design
  effect/calibration/negative controls/ablations/reproducibility/safety/truth isolation
  **pass**, shift/learning/performance **finding**, stress/chaos **partial by owner
  deferral**, archive/recovery **pass**.
- **Checks:** **355** non-DB, **87** DB, **195** unit, **29** Phase 7, **2** chaos; Ruff/format
  clean (244 files); mypy **134 files**; import-linter **6/6**; `migrate-check` head `0018`;
  secret scan clean and `pip-audit` no known vulnerabilities; `replay_equal=true`;
  `immune:phase7` healthy at `0018` with API/UI/metrics probes.
- **Committed** on `dev` with `progress.md`; no push made. GitHub branch protection for `dev`
  remains an external setting (`gh` is not available here).

### 2026-12-09 — Phase 7 recovery drills closed; load/Docker chaos deferred by owner

- **DLQ engine reprocess:** `immune-maintenance dlq-replay --reprocess` now loads the event at
  the dead-letter offset, verifies its canonical hash against `payload_sha256`, replays the
  log through a fresh `EventTimeEngine` to that offset, and records the replay state hash in
  the drill metadata. A resolved row returns `already_applied`; a changed payload stays
  `poison` with `resolved_at` null and the attempt count incremented.
- **`BOUND_EXCEEDED`:** a superseding receipt 8 days after its target with a 1-day bound
  records `bound_exceeded=true` and `replay_length=2`.
- **Kill between snapshot and cursor:** literal `SIGKILL` of a subprocess holding an
  uncommitted `state_snapshot` insert left 0 partial snapshot rows, the cursor unchanged at
  5, and the last committed snapshot restorable.
- **Owner scope decision (2026-12-09):** defer the 50×/100× load drill and the Docker
  notification-loss/WMS-ack-loss drills. Deterministic notification-fallback and WMS-ack
  control tests remain; the performance gate already fails. The stress/chaos gate stays an
  explicit **partial finding**, not a pass. `artifacts/reports/phase7/chaos.json` records
  `status: partial`, `reason: owner_scope_deferral`.
- **Checks:** Ruff/format clean (244 files); mypy **134 files**; non-DB **355 passed**, unit
  **195**, Phase 7 **29**, chaos **2**, DB **87**; docs tests pass. `gates-final.json`
  regenerated: `archive_recovery` **pass**, `stress_chaos` **finding**.
- **No commit made**; working-tree state.

### 2026-12-09 — `make verify-phase7` passes as a single target

- With `IMMUNE_DATABASE_URL`/`IMMUNE_TEST_DATABASE_URL` set to the Compose PostgreSQL, the
  operator run of `make verify-phase7` completed and printed
  `Phase 7 verification complete (detection holdout and Docker-only chaos are recorded separately).`
- The target covers lint/format, mypy **134 files**, import-linter **6/6**, unit **194**,
  property **10**, contract **34**, golden **9**, API **25**, Phase 7 **28**, chaos **2**,
  detection **50**, triage **30**, learning **33**, eval **44**, recovery **2**, perf **3**,
  `migrate-check` (head `0018`), DB invariants **84**, security and `eval-scale-smoke`.
- Remaining Phase 7 evidence: DLQ engine reprocess, `BOUND_EXCEEDED`/literal kill,
  50×/100× load, notification-loss and WMS-ack-loss Docker drills. These are exit-gate
  evidence items, so skipping them leaves the gate explicitly partial unless the project
  owner records a scope decision.
- **No code change in this turn**; documentation/status only. **No commit made.**

### 2026-12-09 — `make verify-phase7` reaches `migrate-check`; DB URL prerequisite

- Operator ran `make verify-phase7` in the host shell. Every test segment passed:
  Ruff/format, mypy **134 files**, import-linter **6/6**, unit **194**, property **10**,
  contract **34**, golden **9**, API **25**, Phase 7 **28**, Phase 7 chaos **2**, detection
  **50**, triage **30**, learning **33**, eval **44**, recovery **2**, perf **3**.
- The target stopped at `migrate-check` with `IMMUNE_DATABASE_URL is required` (exit 2):
  the shell had no database URL exported. Local precondition, not a code failure; the same
  check passes against `127.0.0.1:55432/immune`.
- Remaining gate segments were run separately: `security` **pass** (secret scan clean,
  `pip-audit` no known vulnerabilities) and `eval-scale-smoke` **exit 0** (selected
  `innate_only`).
- To produce the single-target line, export
  `IMMUNE_DATABASE_URL=postgresql+psycopg://immune:$POSTGRES_PASSWORD@127.0.0.1:55432/immune`
  and `IMMUNE_TEST_DATABASE_URL` to the same value (Phase 4–6 gate precedent, Compose
  PostgreSQL), then rerun `make verify-phase7`.
- Still open: DLQ engine reprocess, `BOUND_EXCEEDED`/literal kill, 50×/100× load,
  notification/WMS-ack Docker drills, the single-target gate line, commit and sign-off.
- **No code change in this turn**; documentation/status only. **No commit made.**

### 2026-12-09 — `immune:phase7` Compose probes pass at `0018`

- Rebuilt and started the Compose stack (`docker compose up -d --build --wait`, 5.9 s).
  All services healthy: postgres, api, worker, control-writer, simulator, ui.
- `docker compose run --rm migrate alembic current` reports **`0018 (head)`**.
- Live probes: API `/healthz` 200 (`status=ok`), `/readyz` 200 (`storage=postgresql`),
  UI `/healthz` 200, `/metrics` exposes `immune_*` counters/histograms.
- Authenticated audit/learning read endpoints return 401 without a configured API
  credential; not counted as a pass or a failure.
- `artifacts/reports/phase7/chaos.json` remains `status: partial`: DB restart **pass**,
  notification-loss/WMS-ack loss **not_run**.
- Still open: notification/WMS-ack drills, 50×/100× load, DLQ engine reprocess,
  `BOUND_EXCEEDED`/literal kill, single-target `make verify-phase7`, commit and sign-off.
- **No code change in this turn**; documentation/status only. **No commit made.**

### 2026-12-09 — `immune:phase7` Compose healthy; DB-restart drill rerun

- `make phase7-chaos` rebuilt `immune:phase7` in **188.2 s**. All services became healthy:
  postgres, api, worker, control-writer, simulator, ui; the one-shot migrate exited 0.
- PostgreSQL restart drill: **pass**. `artifacts/reports/phase7/chaos.json` reports
  `status: partial`, `database_restart: pass`, `notification_loss: not_run`,
  `wms_ack_loss: not_run`.
- Still open: notification-loss and WMS-ack-loss drills, 50×/100× load, DLQ engine reprocess,
  `BOUND_EXCEEDED`/literal kill, API/UI/metrics probes beyond container health, single-target
  `make verify-phase7` and report sign-off.
- **No code change in this turn**; documentation/status only. **No commit made.**

### 2026-12-09 — Phase 7 completion verification pass

- Final non-database suite: **354 passed**, 85 deselected. DB suite: **84 passed**.
  `scripts/migrate_check.py`: `migrations applied cleanly; head=0018`.
  `verify_replay`: `replay_equal=true`.
- Final gate file `artifacts/evidence/gates-final.json`: primary precision **fail**,
  count efficiency **fail**, calibration Brier/recall/latency/design effect/negative controls/
  ablations/reproducibility/safety/truth isolation **pass**, distribution shift/learning/
  performance/recovery/chaos **finding**.
- Still open: DLQ engine reprocess, `BOUND_EXCEEDED`/literal kill, 50×/100× load and
  notification/WMS-ack Docker drills, Compose probes, single-target `make verify-phase7` and
  report sign-off.
- **No commit made** for completion code/evidence; working-tree state.

### 2026-12-09 — Phase 7 completion evidence assembled (C1–C7)

- **C1:** calibration Brier gate **pass** (0.240783 vs 0.249866); distribution shift
  **finding** (11.6755-point precision drop); mandatory-gate completeness test added.
- **C2:** ablation gate **pass**; all adaptive arms worse than `innate_only` (mean precision
  delta −0.41 to −0.52), none Holm-significant. Legitimate clean run **0 cases**; profile-noise
  run **3 false-alarm cases** (finding). Variant tags reported; named variants `not_run`
  because the frozen simulator does not contain them.
- **C3:** count efficiency **fail** — relative value gain **−33.86%** (95% −56.76% to
  −12.04%) at the 1.0 budget; per-seed −12.04/−32.78/−56.76%. Negative finding published.
- **C4:** learning-on/frozen/strong-baseline identical (precision 0.694158, recall 0.841667);
  266 labelled, 25 censored; learning holdout sealed; **exploratory finding**.
- **C5:** archive SHA `3b124ae6…`; fresh-DB restore inserted 278 events at offsets 8723–9000;
  headless rebuild equal at state hash `1cbc0245…` over 1,560 events and 61 windows; retention
  dry-run 0 eligible. DLQ engine reprocess, `BOUND_EXCEEDED` and literal kill still open.
- **C6:** notification safety-poll fallback test added; WMS-ack-loss covered by Phase 5 control
  test; Docker DB restart passed; 50×/100× load and notification/WMS-ack Docker drills
  `not_run`.
- **C7:** reference workload **4,378.983 s** (72.98 min) for 122,893 events and 172,801 ticks,
  14.809 ms/event including ticks; **600 s target missed** — measured finding.
- **Final gates:** primary precision **fail**, recall/latency/design-effect/calibration/
  ablations/negative-controls/reproducibility/safety/truth-isolation **pass**, shift/learning/
  performance/recovery/chaos **finding**, count efficiency **fail**. The Phase 7 gate remains
  not met until the open recovery/chaos/Compose/sign-off items close.
- **Checks:** unit **194**, Phase 7 **28**, chaos **2**, Ruff/format clean, mypy **134 files**;
  DB **84** and `migrate-check` pass; `replay_equal=true`.
- **No commit made** for the completion code/evidence; working-tree state.

### 2026-12-09 — Phase 7 functional completion plan

- Added `docs/phases/phase-7-completion-plan.md`: a minimal, gate-focused execution plan for
  the remaining Phase 7 work. It sequences C1 gate/report correctness (calibration Brier and
  shift gate), C2 ablations/controls, C3 count efficiency, C4 learning exploratory, C5
  archive/DLQ/projection rebuild, C6 chaos, C7 performance and C8 commit/verify/sign-off.
- Current results are recorded as final and must be published unchanged: primary holdout
  precision **0.665049** (fail), recall **0.856250** (pass), profile-B precision drop
  **11.68 points** (finding). The plan does not reopen the holdout or tune post-unseal.
- Edge cases are explicitly deferred: V-detector/clonal, full lot-expiry ledger, online
  projection swap, real WMS/pilot security, learning holdout, object-store archive backend,
  multi-warehouse/broker/multi-tenant and contract/UI changes.
- Linked the plan from the Phase 7 report, implementation plan, README and status report.
- **Checks:** `pytest tests/integration/contract/test_docs.py -q` **2 passed**;
  `git diff --check` clean. Documentation only; no code or migration change.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-09 — Phase 7 holdout evaluated once; primary precision fails

- The six holdout cells completed (profile A and B for seeds 2027/2031/2032) with no failed
  cells. The primary result is from `ds-3e4f0c763001536797c2` (2027 profile A).
- Primary holdout: precision **0.665049** (two-level cluster **0.618932–0.708738**),
  recall **0.856250** (**0.815625–0.893750**), 274 TP, 0 FP, 46 FN, 138 unresolved,
  320 injection episodes, 412 eligible cases. **Primary precision gate: fail.** Recall gate:
  pass. Design effect **1.002433/1.003135**; ESS **411/319**; Brier **0.240783**.
- Replication seeds: 2031 precision **0.664216**, recall **0.846875**; 2032 precision
  **0.664269**, recall **0.865625**.
- Profile-B holdout: precision **0.548293**, recall **0.786458** (per-seed 0.5381/0.5580/
  0.5488 and recall 0.7719/0.7969/0.7906). Precision drop **11.6755 points** exceeds the
  10-point limit and is a **finding**; recall drop **6.979 points** is within 15 points.
- Campaign manifest hash: `dbbb802bc07a05f604776d25eca4fc52dbe4b7acc9b236cf00b151884ddf1ce0`.
- Gates: primary precision **fail**, recall/latency/design-effect/negative-controls/safety/
  truth-isolation **pass**, distribution shift **finding**; calibration Brier, count
  efficiency, ablations, learning scale, chaos, recovery, performance and reproducibility
  remain `not_run` (replay separately verified).
- Two report-only bugs were fixed: holdout `run_id`/noise-profile identity and missing
  profile-B shift aggregation. No scoring, protocol, threshold or calibration change after
  unseal; the holdout was opened once. The 15-minute watchers were deleted.
- **Checks:** final holdout campaign 17/17 tasks completed, failed list empty; unit **194**,
  Phase 7 **25**, chaos **1**, Ruff/format clean, mypy **133 files**.
- **No commit made** for the report-only fixes or regenerated protocol; working-tree state.

### 2026-12-09 — Primary holdout result; profile-B identity bug and rerun

- The holdout campaign produced the primary result for `ds-3e4f0c763001536797c2` (2027
  profile A): precision **0.665049** (two-level cluster **0.618932–0.708738**), recall
  **0.856250** (**0.815625–0.893750**), 274 TP, 0 FP, 46 FN, 138 unresolved, 320 injection
  episodes and 412 eligible cases. Primary precision gate **fail**; recall gate **pass**;
  design effect **1.002**/**1.003**, not underpowered.
- Replication: 2031 precision **0.664216**, recall **0.846875**; 2032 precision
  **0.664269**, recall **0.865625**.
- The three profile-B holdout cells failed before reading evidence: `ScoringTask` replaced
  the run id and seed but not the scenario `noise_profile`, so generated dataset IDs did not
  match the bound profile-B IDs. No profile-B metric was produced. Fixed `_scenario_for` to
  apply the task noise profile and added a regression test; profile-B rerun started.
- **Checks:** unit **194**, Phase 7 **25**, chaos **1**; Ruff/format and mypy clean for the
  affected files.
- **No commit made** for the bug fix; working-tree state.

### 2026-12-09 — Holdout run-id bug fixed; evaluation rerun started

- The first holdout campaign after unseal failed all six holdout cells before reading any
  evidence: the campaign derived the holdout `run_id` from the scenario **filename** while
  `holdout-prepare` bound it from the scenario `run_id`, producing different dataset IDs.
  The identity guard caught the mismatch; `holdout_read` remained false and no holdout
  metric was produced.
- Fixed `scoring_tasks` to use the scenario `run_id` for holdout cells and added the
  `_holdout_run_id` regression test. No protocol, threshold, matcher or calibration change.
- Re-ran the holdout campaign with resume. Calibration/self cells are reused; the six sealed
  and unsealed datasets are now addressed by their bound IDs.
- **Checks:** Ruff/format clean; mypy **133 files**; unit **194**, Phase 7 **24**, chaos **1**.
- **No commit made** for the bug fix; working-tree state.

### 2026-12-09 — Powered holdout opened once; holdout evaluation started

- Both sign-off roles authorized the unseal. All six regenerated datasets were opened with
  the frozen baseline `080e36d6…` and calibrator `a1a48b37…` under protocol
  `8ba543a9fd7c0901ffe8e9ef1889fe8470baa3f6b035c5e8e970817e1ee01cd8` (code `17dd1f1`).
- `DETECTION_UNSEAL.json` records were written for `ds-3e4f0c763001536797c2` (primary,
  2027 profile A), `ds-64a79c9b71e457cdb3b1` and `ds-c4cab16f5886558ca53f` (replication),
  and `ds-19a0e69afd3c5ac08fc3`, `ds-438c8253355b5101a23a`, `ds-d6bdda03e0245a288f80`
  (profile B). Each access log has `detection_holdout_opened`.
- Opening is one-way; no post-unseal config, matcher or calibration change is permitted.
- Started the holdout campaign with three workers and resume. Completed calibration/self
  cells are reused; only the six holdout cells need scoring. Log:
  `artifacts/eval-holdout-17dd1f1.log`.
- **No holdout metric exists yet.** The report and gate status remain pending.
- **No commit made** for the unseal records/protocol; they are runtime artifacts and the
  protocol change is working-tree state.

### 2026-12-09 — Recalibration under `17dd1f1` completed

- Campaign `campaign-7bba300ad99f5c8c` completed **14/14** cells under the regenerated
  protocol `8ba543a9…` and committed code `17dd1f1`: one self baseline, ten calibration
  seeds and three profile-B shift seeds. No cell failed.
- Selected arm: **`innate_only`**. Frozen baseline:
  `080e36d6973733591bc9316c27000055ce22ac31e321babfd97318ec46da0d61`; calibrator:
  `a1a48b37c804bc0ac583c1afc6052c58a3f09e78fbefe6f2c557afa568a8c3ff`.
- Calibration result: precision **0.678452** (0.659611–0.697185), recall **0.847500**
  (0.829167–0.865417), 2034 TP, 0 FP, 366 FN, 964 unresolved, 2400 injection episodes and
  2998 eligible cases. Precision design effect **1.000334**, ESS **2997**; recall design
  effect **1.000417**, ESS **2399**; Brier **0.241368**; median latency 0 h, p90 1 h.
- Shift: profile-B precision **0.572308**, recall **0.775000**; precision drop
  **0.106145** is a **finding** against the 0.10 limit; recall drop 0.0725 is within the
  0.15 limit.
- Campaign manifest hash:
  `c9d36fbf2c785a1c903f130284ca2c8286838a69f9c0a82533ea4edb538ce288`.
- Gates: primary precision **fail** on calibration, recall/latency/design-effect/negative
  controls/safety/truth isolation **pass**, distribution shift **finding**; calibration
  Brier, count efficiency, ablations, learning scale, chaos, recovery, performance and
  reproducibility remain `not_run` (replay is verified separately).
- The six powered-holdout datasets remain **sealed and unopened**; unseal requires explicit
  `evaluation_owner` and `project_owner` sign-off.
- **Checks:** campaign 14/14 completed; pooled/gates/manifest written. The 15-minute watcher
  was deleted. No code change in this turn.
- **No commit made** for the regenerated protocol or docs; they remain working-tree state.

### 2026-12-09 — Holdout regenerated under `17dd1f1`; recalibration started

- Reset the unbound protocol identity, regenerated the six powered holdout datasets with
  `--code-version 17dd1f1`, and rebound the protocol. Every dataset has **320 eligible
  injection episodes**, **40 per archetype**; `holdout_power.json` reports `passes: true`.
- New protocol hash:
  `8ba543a9fd7c0901ffe8e9ef1889fe8470baa3f6b035c5e8e970817e1ee01cd8`. New primary
  dataset: `ds-3e4f0c763001536797c2` (seed 2027, profile A). Replication seeds 2031/2032 and
  profile-B datasets were regenerated too.
- The old `4af5a92` holdout remains sealed and unused; it will not be opened. The old
  `4af5a92` calibration campaign is historical only.
- Started fresh calibration/self/shift campaign `campaign-7bba300ad99f5c8c` with three
  workers and resume under committed code `17dd1f1`.
- **Checks:** `holdout-prepare` `passes: true`; `holdout-bind` produced the new hash and six
  identities. Docker DB-restart and the non-DB gate remain as recorded.
- **No commit made** for the regenerated protocol; it remains uncommitted working-tree
  state (AGENTS.md rule).

### 2026-12-09 — Phase 7 non-DB gate and migration check pass

- Ran the non-DB Phase 7 gate equivalents after the mypy fix: Ruff/format clean, mypy
  **133 files**, import-linter **6/6**, unit **194**, property **10**, contract **34**,
  golden **9**, API **25**, Phase 7 **23**, Phase 7 chaos **1**, detection **50**, triage
  **30**, learning **33**, eval **44**, recovery **2**, perf **3**, security **4**, secret
  scan clean. `eval-scale-smoke` completed and `verify-replay` reported `replay_equal=true`.
- With the Compose PostgreSQL available, `scripts/migrate_check.py` printed
  `migrations applied cleanly; head=0018`, and `pytest -m db tests/integration/db` passed
  **84 tests**.
- **Code-version correction:** the committed Phase 7 tree is at `17dd1f1`, but the calibrated
  campaign and sealed holdout were prepared under `4af5a92`. No holdout was unsealed. The
  old holdout remains sealed and unused; the protocol identity will be reset and the six
  powered datasets regenerated with `--code-version 17dd1f1`, then rebound and recalibrated.
  This is required so the final holdout evidence names the code that produced it.
- **No commit made** in this turn; the regenerated protocol will remain uncommitted until an
  explicit commit request.

### 2026-12-09 — Fix CI mypy unused-ignore on the event TypeAdapter

- CI `make typecheck` failed at `src/immune/domain/events.py:480` with
  `Unused "type: ignore" comment`. Local mypy 1.20.2 required the suppression for
  `TypeAdapter(TypeForm(EventDiscriminated))`, while the CI environment considered it unused.
- Replaced the environment-sensitive `# type: ignore[arg-type]` with
  `cast(Any, TypeForm(EventDiscriminated))`. Runtime behaviour is unchanged; the event
  adapter still validates the discriminated union.
- **Checks:** Ruff check/format clean; mypy **133 files** pass; contract/golden/API suites
  **68 passed**; full non-DB suite **348 passed** (85 deselected).
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-08 — Project OpenCode config for agent permissions

- Added `opencode.json` with the project-level OpenCode permission block
  (`bash: allow`, `edit: allow`) requested by the user.
- **Checks:** `python3 -m json.tool opencode.json` confirms valid JSON; no code tests
  affected.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-08 — Phase 7 calibration/self/shift campaign complete

- The bound campaign `campaign-7d5fe8538fdc54ce` (protocol `a2bbb17…`, code `4af5a92`)
  completed **14/14 scoring cells** with two workers and resume: self baseline, ten
  calibration seeds, three profile-B shift seeds. No cell failed.
- Selected arm: **`innate_only`**. Frozen calibrator:
  `ab025d0717ee6fbf0e1b27141936bba81777ac60211f710498b3b1bf72d9bc6c`; baseline:
  `5083c10d5802824d6f772008a68fd6e14f0c0858821b5473f4cd6ddf94c05d87`.
- Calibration pooled result: precision **0.678452** (two-level cluster 95%
  **0.659611–0.697185**), recall **0.847500** (**0.829167–0.865417**), 2034 TP, 0 FP,
  366 FN, 964 unresolved, 2400 injection episodes and 2998 eligible cases. Precision design
  effect **1.000334**, ESS **2997**; recall design effect **1.000417**, ESS **2399**;
  Brier **0.241368**; median latency 0 h, p90 1 h.
- Shift: profile-B precision **0.572308**, recall **0.775000**; precision drop
  **0.106145** exceeds the pre-registered 0.10 limit and is recorded as a **finding**;
  recall drop 0.0725 is within the 0.15 limit.
- Gates: primary precision **fail** on calibration (0.678 < 0.80), recall **pass**,
  latency **pass**, design effect **pass**, distribution shift **finding**, negative
  controls **pass**, safety/truth isolation **pass**; calibration Brier, count efficiency,
  ablations, learning scale, chaos, recovery, performance and reproducibility remain
  `not_run` (replay is verified separately).
- The powered holdout remains **sealed and unopened**; the six `DETECTION_UNSEAL.json`
  records and the holdout campaign are still pending owner sign-off.
- **Checks:** campaign 14/14 completed; `pooled.json`/`gates.json` written; no code change in
  this turn. The 15-minute watcher was deleted.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-08 — Phase 7 campaign code-version guard and worker targets

- Fixed a holdout workflow defect: campaign tasks could generate datasets with the default
  code version `dev` while the sealed holdout was prepared and bound with `4af5a92`. The
  holdout task then could never match its sealed dataset and could run for hours before
  failing the unseal check.
- `CampaignSpec.code` now defaults to the bound `holdout.code_version` when the protocol
  identity is bound. `CampaignSpec` refuses `--holdout` early if the requested code version
  does not reproduce the bound dataset IDs, or if any bound dataset directory is missing.
  `ScoringTask.expected_dataset_id` checks the generated holdout dataset identity at run time.
- `make eval-scale` and `make eval-holdout` now pass `--workers $(P7_WORKERS)` and `--resume`;
  `P7_WORKERS` defaults to 1 and can be set by the operator.
- **Checks:** Ruff/format clean; mypy **133 files**; **25** phase7 tests and **1** phase7
  chaos test pass (three new campaign tests: bound code version, missing bound datasets and
  code-version mismatch); unit suite **189 passed**.
- **Not run:** full campaign, holdout unseal/evaluation, `make verify-phase7`, notification/
  WMS-ack drills and projection rebuild.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-08 — Powered holdout prepared and bound; Docker DB restart drill

- `immune-eval holdout-prepare` completed: six detection-holdout datasets (seeds `2027`,
  `2031`, `2032` × profile A/B), **320 eligible injection episodes each**, **40 per
  archetype**, 320 injections per dataset. `holdout_power.json` reports `passes: true` and
  the old two-day slice remains sealed.
- `immune-eval holdout-bind` wrote the six dataset IDs, manifest hashes, truth hashes, split
  config hash and code version `4af5a92` into `configs/eval/phase7_protocol.v1.yaml`. The
  bound protocol hash is
  `a2bbb17deb1a435e571748fcca09e03161ee805bc6d7fc40694702f2349f2d43` (pre-bind hash was
  `84b99e43…`). Identity binding changed the protocol hash as expected before unseal.
- `make phase7-chaos` rebuilt `immune:phase7` (209 s) and all Compose services became
  healthy. The PostgreSQL restart drill passed; notification-loss and WMS-ack-loss drills
  remain `not_run`; the chaotic script output is `status: partial`.
- An attempted holdout campaign without a `DETECTION_UNSEAL.json` was interrupted after
  several hours. It was running the full calibration/self/holdout matrix with the default
  one worker; no holdout metric was produced. The unseal command must use the real dataset
  paths and frozen artifact hashes, not placeholders.
- **Checks:** holdout power `passes: true`; bind output has six identities and the new
  protocol hash; `make phase7-chaos` exit 0 with the partial result above. `make verify-phase7`
  and the full campaign were not run.
- **No code change in this turn**; documentation/status only. No commit made.

### 2026-12-08 — Phase 7 database invariants verified

- The user environment applied migration `0018` to the Compose PostgreSQL
  (`postgresql+psycopg://immune@127.0.0.1:55432/immune`) and ran `make test-db-invariants`.
  Result: **84 passed**, including `tests/integration/db/test_phase7_recovery.py` (3 tests),
  `test_phase6_learning.py` (head updated to `0018`), the grant matrix, dead-letter terminal
  updates and the append-only recovery ledger.
- Confirmed the database is healthy and reachable at `127.0.0.1:55432`; the local throwaway
  cluster `/tmp/opencode/immune-pg` does not exist, so this is the Compose PostgreSQL path.
- `IMMUNE_TEST_DATABASE_URL` was pointed at the same migrated database for this run.
- **Still pending:** `make migrate-check` (empty-database migration evidence),
  `make verify-phase7`, Compose service probes beyond PostgreSQL, Docker chaos and the
  powered holdout. The detection and learning holdouts remain sealed.
- **No code change in this turn**; documentation/status only. No commit made.

### 2026-12-08 — Phase 7 core implementation

- Added the frozen protocol and campaign matrix (`configs/eval/phase7_protocol.v1.yaml`,
  `phase7_campaign.v1.yaml`, `phase7_campaign_smoke.v1.yaml`) and powered/chaos scenario
  configs (`eval_calibration_powered`, `eval_self_powered`,
  `eval_detection_holdout_powered`, `eval_reference_120d`, `profile-chaos.v1`).
- Added `immune/eval/protocol.py` (validation, protocol/matrix hashing, holdout identity),
  `immune/eval/campaign.py` (deterministic cell IDs, spawn process pool, resume, per-cell
  manifests, power check, identity binding, campaign manifest), `immune/eval/oof.py`
  (five folds of two calibration seeds, frozen final calibrator), `immune/eval/pooled.py`
  (pooled counts, Wilson and two-level cluster intervals, design effect/ESS, Holm gates and
  pooled report writers), and extended `immune/eval/stats.py`.
- Split scoring from calibration in `immune/eval/detection.py` (`score_detection`,
  `evaluate_arm_results`, optional frozen baseline) without changing the Phase 4 wrapper
  behaviour or golden hashes. Added `open_detection_holdout` and one-way access logging in
  `immune/eval/splits.py`; harness and scoring keep the default refusal and allow a read only
  under a matching unseal record.
- Added migration `0018` (dead-letter `replay_attempts`/`last_replay_at`/`resolution_code`,
  append-only `ops.recovery_drill`, terminal-only update and no-delete triggers, least-
  privilege grants), `immune/domain/recovery.py`, `immune/application/recovery.py`,
  in-memory/PostgreSQL recovery repositories, `immune/adapters/db/archive.py`
  (archive/restore/retention) and the `immune-maintenance` CLI.
- Added `immune-eval campaign|holdout-prepare|holdout-bind|holdout-unseal|holdout-status`,
  `scripts/verify_replay.py`, `scripts/phase7_chaos.sh`, Make targets `test-phase7`,
  `test-phase7-chaos`, `eval-scale`, `eval-scale-smoke`, `eval-holdout`, `verify-replay`,
  `verify-phase7`, and marker `phase7`/`phase7_chaos`/`replay`.
- Added ADR-0027..0030, `docs/evaluation-at-scale.md`, `docs/phases/phase-7-report.md`,
  evaluation/power/determinism/runbook/README/implementation-plan/status-report updates.
- **Checks:** Ruff/format clean; mypy **133 files**; import-linter 6/6; **25** phase7 tests
  and **1** phase7 chaos test pass; `scripts/verify_replay.py` exit 0
  (`replay_equal=true`, sequential vs 2-worker pool); smoke campaign completed two
  calibration cells, selected `innate_only`, pooled precision **0.7619** (0.5417–0.9536),
  recall **1.000**, design effect 1.05, ESS 20.0, random/shuffled/detector-free controls did
  not beat the real result; `test_docs.py` **2 passed**.
- **Not run:** PostgreSQL `0018` migration/DB tests, `make migrate-check`,
  `make verify-phase7`, Compose, Docker chaos, full ten-seed campaign, powered holdout
  generation/unseal/evaluation, projection rebuild, archive/retention on PostgreSQL and the
  reference-workload timing. The detection and learning holdouts remain sealed.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-08 — Phase 7 implementation plan

- Added `docs/phases/phase-7-evaluation-at-scale.md` (Version 1.0, **Planned**): the execution
  baseline for pre-registration and the one-time detection-holdout unseal, powered holdout and
  campaign datasets, process-pool campaign orchestration, pooled Wilson/two-level
  cluster-bootstrap statistics with design effect and effective sample size, out-of-fold
  calibration and a frozen tournament arm, distribution shift and held-out variants, negative
  controls, ablations, learning/triage scale, stress and chaos, archive/retention/DLQ
  replay/projection rebuild, performance toward the <10-minute reference workload, run
  manifest and replay verification, migration `0018`, tests, ADRs and the Phase 7 gate.
- The plan records fifteen decisions to confirm before implementation, including the powered
  holdout identity, campaign budget, recall-gate rule, primary interval, multiplicity, unseal
  authority, learning-holdout decision, learning-worker decision, archive/DLQ/rebuild
  semantics, the `0018` grant change, the lot-expiry ledger deferral, the performance target
  and Docker-only drills.
- Linked the plan from `docs/implementation-plan.md`, `README.md` and `docs/status-report.md`;
  updated the Phase 7 overview/status/next list in this file. The detection and learning
  holdouts remain sealed.
- Documentation only; no source, test, migration, contract, schema, fixture or configuration
  change. Migration head remains `0017`; no Phase 7 campaign has run.
- **Checks:** relative-link audit over the changed documents found no missing links;
  `pytest tests/integration/contract/test_docs.py -q` passed **2 tests**; `git diff --check`
  clean. Code suites were not rerun because no code changed.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-08 — Phase 6 committed

- Committed the Phase 6 implementation, migration `0017`, tests, configs, tooling, ADRs,
  protocols, reports, newcomer status report and Phase 4–6 sign-off in one commit `661ca9e`
  (`feat(phase6): add learning loop, audits, API/UI, and docs`).
- Working tree is clean; the commit is local and has not been pushed.
- No code checks were rerun for this commit; it records the tree already verified by
  `make verify-phase6` (**81 DB tests**, head `0017`, healthy `immune:phase6` Compose probes).
- **Commit:** `661ca9e` (explicitly requested 2026-12-08).

### 2026-12-08 — Phase 4–6 document sets signed off

- Recorded the project-owner sign-off (2026-12-08) of the Phase 4, 5 and 6 document sets:
  `docs/phases/phase-4-report.md` with ADR-0017/0018 and `docs/detection.md`,
  `docs/phases/phase-5-report.md` with ADR-0019 to ADR-0022 and `docs/triage.md`, and
  `docs/phases/phase-6-report.md` with ADR-0023 to ADR-0026 and `docs/learning.md`.
- Added a sign-off line to each phase report; updated the status table, phase overview, Next
  list and Blocked section in this file. Updated `docs/status-report.md` so its phase table and
  immediate-next list reflect the sign-off.
- The detection and learning holdouts remain sealed. This sign-off does not open either
  holdout: the learning holdout still needs a separate decision and signed access record, and
  the detection holdout remains sealed until the Phase 7 unseal record.
- Documentation only; no source, test, migration, contract or configuration change.
- Checks: relative-link check over the changed documents passed; `git diff --check` clean.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-08 — Newcomer project status report

- Added `docs/status-report.md`: a plain-language snapshot of what IMMUNE is, what Phases 0–6
  deliver, the verified gate evidence, published detection/learning/triage results, safety
  guarantees, known limitations and the Phase 7/8 roadmap. It separates verified results from
  caveats (underpowered runs, sealed holdouts, the negative triage finding) and records that
  Phase 6 is uncommitted.
- Linked the report from `README.md` next to the living progress log and updated the
  `Documentation` status row.
- Documentation only; no source, test, migration, contract or configuration change.
- Checks: relative-link check over the new report and changed docs passed; no code suites were
  rerun because no code changed.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-07 — Phase 6 Compose endpoint probes passed

- Probed the running `immune:phase6` stack. API `/healthz` and `/readyz` (`storage=postgresql`)
  pass; UI `/healthz` and `/learning` return 200.
- `/v1/runs/run-2026-01-05-a/learning/status` returns `mode=frozen`,
  `policy_version=policy.learning.v1`, config hash
  `06a6e13927b3791710a7604dc10877837a68224752a343ef26586ad714a82a29` and
  `learning_enabled=false`.
- `/learning/fitness`, `/learning/memory`, `/learning/checkpoints` and `/learning/audits` return
  `{"items":[],"next_cursor":null}`; `/learning/report` returns frozen mode with zero labels and
  zero censored cases.
- `/metrics` exposes `immune_learning_*` counters/histograms and the truth-label rejection
  counter at zero. `/v1/runs/run-2026-01-05-a/audit/verify` returns `audit_chain_ok=true`.
- **Phase 6 is fully verified.** Remaining work is sign-off/Compose decision-free: review the
  Phase 6 report/ADRs, decide on the learning holdout, and enable branch protection. No commit
  made.

### 2026-12-07 — Phase 6 Compose build and health verified

- `docker compose up -d --build --wait` built `immune:phase6` in **138.8 s**. All six
  long-running services are healthy: postgres, api, worker, control-writer, simulator and ui.
  The one-shot `migrate` exited successfully and
  `docker compose run --rm migrate alembic current` reports `0017 (head)`.
- **Remaining:** probe the learning read endpoints (`status`, `fitness`, `memory`,
  `checkpoints`, `audits`, `report`), `/metrics` learning counters, UI `/learning` and
  `/v1/runs/{run_id}/audit/verify`.
- Documentation/status only; no source, migration or test semantics changed. **No commit made.**

### 2026-12-07 — Phase 6 gate passed (Compose pending)

- `make verify-phase6` passed in the user environment. Final line:
  `Phase 6 verification complete (Compose is verified separately).`
- Evidence: Ruff/format clean; mypy **123 files**; import-linter **6/6**; **166 unit**, 10
  property, 34 contract, 9 golden, 25 API, 33 learning, **2 learning-perf**, 30 triage, 44 eval,
  2 recovery, 3 perf, **81 DB**, 4 security; secret scan clean; `pip-audit` no known
  vulnerabilities; migration and `migrate-check` head `0017`.
- The first DB run was **80/81**; the `learning.retirement` optional filter raised
  `AmbiguousParameter` for a `NULL` bind. The four affected filters now use
  `CAST(:family AS text)` / `CAST(:shift_key AS text)`; the rerun passed **81/81**.
- Learning report: protocol hash
  `551012732cb4abb5077dcc2ce5255140c7feb171529d8a1b96fba44c0cd60197`, report hash
  `42db45e2ee1a4a3f56830e61d6cf3d7862badae2534fc05f24db64595f2cd7b2`, precision 0.889,
  recall 1.000 for all three arms, fitness 0.800, IPW recall 0.889 [0.889-0.889], one censored
  case, negative-control fitness 0.750.
- **Remaining:** build/probe `immune:phase6` Compose and record learning endpoints/audit
  verification. The learning and detection holdouts stay sealed.
- **No code change in this turn**; status/documentation only. No commit made.

### 2026-12-07 — Phase 6 PostgreSQL list-filter fix

- The user environment applied migration `0017` and ran the 81 Phase 6 DB tests: **80 passed,
  1 failed** in `test_repository_roundtrip` because `learning.retirement` used
  `(:family IS NULL OR family=:family)`; psycopg could not infer the type of the `NULL`
  parameter (`AmbiguousParameter`).
- Fixed all four optional filters in `PostgresLearningRepository` (`list_calibration`,
  `list_audit_samples`, `list_audit_labels`, `list_retirements`) with explicit
  `CAST(:family AS text)` / `CAST(:shift_key AS text)`.
- **Checks:** Ruff/format clean; mypy clean for the adapter. The PostgreSQL suite was not
  re-run in this environment; rerun `make test-db-invariants` and expect **81 passed**.
- **No commit made.**

### 2026-12-07 — Phase 6 gate helper polish

- `scripts/migrate_check.py` now asserts the ten `learning` tables after migration, so the
  empty-database check covers Phase 6 rather than only Phase 0–5 relations.
- `make verify-phase6` now prints `Phase 6 verification complete` instead of the Phase 5 text.
- **Checks:** Ruff/format clean; the migration check itself was not run here because no
  PostgreSQL server is available. **No commit made.**

### 2026-12-07 — Phase 6 learning implementation

- **Labels and fitness:** added `domain/learning.py`, `memory/fitness.py` and
  `application/learning.py`. Case outcomes are the only labels; `human`/`sim_operator` are
  accepted and truth sources are rejected. Count and cost fitness use configured priors;
  `inconclusive`, `duplicate` and `superseded` are counted separately. Credit attribution is
  `highest_pi` with a deterministic family/alarm tie-break; other contributors are reported
  without credit. Late labels are ordered by `(recorded_at, outcome_id)` and open cases are
  censored, not negative.
- **Signature memory:** added `memory/signature.py` with the documented operational key,
  `"unknown"` fallbacks, hit counting, last-outcome ordering, a capped severity uplift and
  response prefill. Plan items gained optional memory fields that are omitted when absent, so
  frozen Phase 5 plan hashes are unchanged. Memory never creates an approval, task, control
  command or stock write.
- **Checkpoints and registry:** added `memory/candidates.py`, checkpoint execution and
  promotion/rollback/retirement/reinstatement in `application/learning.py`. Checkpoints require
  a simulated day boundary and watermark; candidate seeds are deterministic; support, fitness
  margin, false-positive budget and compute cap are enforced. Promotion reuses the Phase 4
  `ArtifactRegistry` with reason `learning_checkpoint`; rollback/reinstatement are
  manager-only and audited. Migration `0017` extends the promotion reason constraint. The
  existing worker process polls day-boundary checkpoints when `IMMUNE_LEARNING_MODE=learning`;
  failures are logged and retried idempotently.
- **Random audits and IPW:** added `memory/audit.py` with an alarm-independent stratified frame,
  proportional allocation, recorded `n_h/N_h` selection probabilities, audit labels separate
  from case fitness, IPW recall, effective sample size, censoring and a deterministic cluster
  bootstrap. The audit reserve is reused from `triage.v1.yaml`; there is no second reserve.
- **Persistence:** added migration `0017` (`learning` tables, append-only/version/checkpoint/
  audit-sample guards, least-privilege grants, promotion reasons), in-memory and PostgreSQL
  learning repositories, and `LearningRepository` ports. Head is `0017`.
- **API/UI:** added learning status/fitness/memory/checkpoint/audit/report read endpoints and
  guarded rollback, reinstatement and audit-label commands with RBAC and idempotency. Extended
  `contracts/openapi/query.v1.yaml`; added a minimal `/learning` UI page.
- **Evaluation:** added `configs/eval/learning_protocol.v1.yaml`, `configs/policy/learning.v1.yaml`,
  `eval/learning.py`, `eval/learning_report.py`, `immune-eval learning-eval`, a gated
  `open_learning_holdout()`, a shuffled-label negative control and a three-arm report. The
  detection holdout stays sealed.
- **Observability:** added learning label/fitness/memory/checkpoint/candidate/promotion/
  retirement/audit/IPW metrics, latency histograms and a truth-label rejection counter.
- **Tests:** added learning domain/service/API/evaluation/DB/perf tests, marker
  `learning`/`learning_perf`, Make targets `test-learning`, `test-learning-perf`,
  `learning-eval`, `learning-perf`, `demo-phase6`, `verify-phase6`, and CI jobs
  `learning`/`learning-perf`.
- **Docs:** added ADR-0023..0026, `docs/learning.md`, `docs/phases/phase-6-report.md`; updated
  README, implementation plan, phase 6 plan status, ADR index and this file.
- **Checks:** Ruff/format clean; mypy **123 files**; import-linter **6/6**; non-DB **324
  passed** (82 deselected); contract **34**; API **25**; learning-perf **2** (10,000 labels ×
  20 candidates 0.010 s; 2,000-resample IPW 0.222 s); `alembic heads` `0017 (head)` and
  offline SQL generation succeeded. The demo learning report has protocol hash
  `551012732cb4abb5077dcc2ce5255140c7feb171529d8a1b96fba44c0cd60197` and report hash
  `42db45e2ee1a4a3f56830e61d6cf3d7862badae2534fc05f24db64595f2cd7b2`: precision 0.889,
  recall 1.000 for all three arms, fitness 0.800, IPW recall 0.889 [0.889-0.889], one censored
  case, negative-control fitness 0.750.
- **Not run:** PostgreSQL migration/DB invariants (expect **81 DB tests** at `0017`),
  `make migrate-check`, `make verify-phase6`, Compose and the learning holdout. These remain
  the Phase 6 gate evidence.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-07 — Phase 6 implementation plan

- Added `docs/phases/phase-6-learning.md` (Version 1.0, **Planned**): label validation and
  censoring, fitness/credit attribution, signature memory, checkpoint candidates with shadow
  evaluation/promotion/rollback/retirement, risk-stratified random audits with IPW, learning
  holdout protocol, migration `0017`, API/UI, observability, tests and the Phase 6 gate.
- The plan records ten implementation decisions to confirm before coding, including the single
  mode source, cost-weighted fitness formula, signature `sku_family` source, candidate scope,
  promotion reason enum, retirement model, audit-label storage, IPW strata, holdout sign-off
  role and minimal UI scope. The detection holdout remains sealed.
- Linked the plan from `docs/implementation-plan.md`, README and `progress.md`; Phase 6 is
  marked planned, not started. No learning code, tables or endpoints exist yet; migration head
  remains `0016`.
- **Checks:** documentation link audit found no missing links; `test_docs.py` **2 passed**;
  `git diff --check` clean. **No commit made** (no commit request in this turn; AGENTS.md rule).

### 2026-12-07 — Assisted-mode go/no-go signed (ADR-0022)

- Added `docs/adr/0022-assisted-mode-go-no-go.md` (**Accepted**): **GO** for assisted mode
  against the deterministic stub WMS; **NO-GO** for real-WMS writes until Phase 8 provides a
  real adapter, credentials, an external idempotency/query-before-retry contract and a measured
  shadow period with zero invariant violations, approval SLA met and precision parity. Default
  control mode remains `shadow`.
- Evidence: 8/8 unit control tests, **6/6** Phase 5 DB tests, **25/25** approval invariants,
  **75/75** DB tests at `0016 (head)`, `make verify-phase5` final line, and the `immune:phase5`
  Compose stack healthy. A host-port collision (throwaway test cluster vs Compose on 55432) was
  resolved by running the test cluster on 55433; Compose stayed on 55432.
- Linked ADR-0022 from the ADR index, `docs/triage.md` §6, the Phase 5 report, implementation
  plan, README and Phase 5 plan. `progress.md` now records Phase 5 as fully verified.
- **Checks:** all evidence above passed in the user environment. **Commit:** included in the
  Phase 5 commit set requested on 2026-12-07; no push.

### 2026-12-07 — Compose verification passed

- `immune:phase5` built and all six long-running services are healthy:
  postgres, api, worker, control-writer, simulator and ui. The one-shot `migrate` service exits
  successfully and `docker compose run --rm migrate alembic current` reports `0016 (head)`.
- Live probes passed: API `/healthz`, `/readyz` (`storage=postgresql`), UI `/healthz`.
  `/v1/plans?run_id=run-2026-01-05-a` and `/v1/runs/run-2026-01-05-a/approvals` return
  `{"items":[],"next_cursor":null}` on the fresh run; `/v1/runs/run-2026-01-05-a/audit/verify`
  returns `audit_chain_ok=true` with a null head hash.
- The Dockerfile now copies `configs/` (required by the Phase 5 policy loaders) and the control
  writer poll loop heartbeats even when a poll fails.
- **Remaining:** assist-mode go/no-go record. Phase 5 is otherwise fully verified.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-07 — Control-writer poll resilience

- `docker compose up --build --wait` then made the API healthy but the control writer unhealthy.
  The poll loop called `process_pending()` before its first heartbeat; a single bad/legacy
  command row or a DB query error could terminate the process before any heartbeat was written.
- The poll loop now catches and logs `control_writer_poll_failed`, writes the heartbeat in a
  `finally` block every cycle, and continues polling. The failure is still logged for
  diagnosis; it is not silently suppressed.
- **Checks:** Ruff clean; mypy **112 files**. Rebuild the `immune:phase5` image and rerun
  Compose. **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-07 — Compose runtime config copy fix

- `docker compose up --build --wait` built `immune:phase5` and migrated successfully, but the
  API container became unhealthy. The runtime image copied `src`, `migrations` and
  `contracts`, but not `configs/`; the new Phase 5 API lifespan loads
  `configs/policy/{triage,costs,control}.v1.yaml` and `configs/eval/valuation.v1.yaml` and
  failed on the missing files. Added `COPY configs ./configs` to the Dockerfile.
- This also fixes the control-writer/worker image, which loads the control policy for its
  polling path.
- **Checks:** Dockerfile-only change; Ruff/format/mypy unaffected. Rebuild and rerun Compose
  probes. **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-07 — Phase 5 gate passed (Compose pending)

- The user environment applied migration `0016`, passed the targeted Phase 5 DB tests and then
  passed **75 DB tests** in `make test-db-invariants`.
- `make verify-phase5` completed successfully; the final line was
  `Phase 5 verification complete (Compose is verified separately).`
- This records the combined gate: Ruff/format, mypy, import-linter, non-DB **287**, contract
  **34**, eval **44**, triage **30**, security **4**, 5,000-case perf slice, migration check,
  DB invariants and the triage curve.
- **Remaining:** build/probe the `immune:phase5` Compose stack and sign the assisted-mode
  go/no-go record. The equal-budget demo remains a negative triage finding (triage 46,000,
  ABC 72,500 at 1.0 budget).
- **No code change** in this turn; documentation/status only. No commit made (no explicit
  commit request; AGENTS.md rule).

### 2026-12-07 — Phase 5 DB timestamp normalization fix

- Fixed `PostgresTriageRepository._as_utc()` to accept psycopg's session-timezone
  `timestamptz` values and convert them with `astimezone(UTC)`. The user environment runs
  `Asia/Colombo`; `ensure_utc()` correctly rejects a non-zero offset, so plan loading failed
  with `timestamp must be UTC (offset 00:00)`.
- This is the same class of adapter-boundary issue previously fixed for `PostgresTruthStore`;
  domain validation remains strict and adapter output is normalized before it reaches the
  domain.
- **Checks:** Ruff clean; mypy **112 files**; non-DB **287 passed**. The PostgreSQL suite was
  not re-run in this environment; rerun `make test-db-invariants` and expect **75 passed**.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-07 — Phase 5 DB test fixture fixes

- Fixed `tests/integration/db/support.py:ensure_run()` to be idempotent
  (`ON CONFLICT (run_id) DO NOTHING`). `ensure_case()` calls it, so tests that had already
  created a run failed with `run_pkey` duplicate-key errors.
- Fixed the two Phase 5 repository DB tests to use the `db_url` fixture instead of
  `db.info.dsn`; psycopg returns a libpq DSN string that `create_database_engine()` correctly
  rejects, while `db_url` is the required `postgresql+psycopg://` URL.
- The user-reported run was **72 passed / 3 failed** (`test_plan_repository_and_immutability`,
  `test_outcome_rejects_truth_source`, `test_audit_repository_chain`). The fixes are test-only;
  no migration, schema, application or contract change.
- **Checks:** Ruff clean; non-DB suite **287 passed**. The PostgreSQL suite was not re-run in
  this environment (no PostgreSQL server); rerun `make test-db-invariants` and expect
  **75 passed**.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-07 — Phase 5 triage and control implementation

- **Case lifecycle:** added `application/case_lifecycle.py` and the `domain/triage.py`
  transition matrix. Active cases attach compatible alarms; cooldown suppression is recorded in
  `triage.suppression`; reopening uses episode ordinal `case_id`, `parent_case_id` and a
  `triage.case_link`. Promotion/supersession and explicit expiry are deterministic. Migration
  `0016` replaces the case-key unique constraint with a partial unique index over active cases.
- **Policy and plans:** added `configs/policy/triage.v1.yaml`, `costs.v1.yaml`, `control.v1.yaml`
  and `configs/eval/valuation.v1.yaml`, plus `application/triage_config.py` and the pure
  `domain/triage.py` severity/cost/guardrail/tie-break functions. `application/triage.py`
  implements the shift barrier, watermark gate, budgets, audit reserve, aging/fairness,
  selected/deferred/suppressed items, immutable plans and revisions, plan hashes and action
  tasks.
- **Approvals and control:** added server-computed target/parameter hashes, immutable
  approvals, L3/L4 RBAC, TTL/SLA, idempotent decisions, outcomes and rejection. The
  `ControlWriterService` implements shadow and assisted modes, reserve-before-WMS,
  consume-with-applied, unknown/retry/reconciliation and restart polling in
  `workers/main.py`. The control sink writes the target/parameters hashes the existing
  database trigger requires.
- **Audit/API/UI:** added in-memory and PostgreSQL audit writers with chain verification,
  `/v1/plans`, `/v1/plans/{id}`, `/v1/runs/{run_id}/approvals`, `/v1/approvals/{id}`,
  `/v1/runs/{run_id}/control-commands`, `/v1/runs/{run_id}/audit/verify`,
  `/v1/cases/{id}/tasks`, decision/outcome/reconciliation commands and the Query OpenAPI
  additions. The UI shows plans, capacity, approval queue, tasks and audit status.
- **Migration `0016`:** plans/items, links, outcomes, tasks, decisions, event sequence,
  suppressions, reconciliations, case/control/approval extensions, immutability/state triggers
  and least-privilege grants. Head is `0016`; offline SQL generation succeeded.
- **Evaluation/tooling:** added `eval/triage.py`, `immune-eval triage-curve`,
  `make test-triage`, `make test-triage-perf`, `make triage-eval`, `make demo-phase5`,
  `make verify-phase5`, CI `triage`/`triage-perf` jobs and Compose image tag `immune:phase5`.
- **Docs:** added ADR-0019/0020/0021, `docs/triage.md`, `docs/phases/phase-5-report.md`;
  updated determinism, event-contract, runbook, README, implementation plan and this file.
- **Checks:** Ruff/format clean; mypy **112 files**; import-linter **6/6**; non-DB **287**;
  contract **34**; eval **44**; triage **30**; perf 5,000 cases **0.92 s**; security **4** and
  secret scan clean; `alembic heads` `0016`. The equal-budget demo is a negative finding:
  triage/detection-only 46,000 cents, ABC 72,500, random 20,500 at the 1.0 budget point.
- **Not run:** PostgreSQL `0016` migration/DB tests, `make migrate-check`,
  `make test-db-invariants`, `make verify-phase5` and Compose, because this environment has no
  PostgreSQL server, Docker daemon or `make`. These remain the Phase 5 gate evidence.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-07 — Phase 5 triage/control implementation plan

- **Plan:** added `docs/phases/phase-5-triage-and-control.md`: a complete Phase 5 execution
  plan covering the case lifecycle/episode identity, cooldown/reopening/suppression, versioned
  severity and integer-cent cost policy, shift-level capacity-constrained triage, immutable
  plans and revisions, approvals/RBAC/TTL/escalation, the audit writer, the control-writer
  saga, shadow/assisted modes, migration `0016`, Query/UI read models, the equal-budget curve,
  tests, sequencing, risks, Phase 6 handoff and nine decisions to confirm.
- **Grounding:** the plan maps the existing code and gaps: `CaseStatus` and immutable
  evidence/shadow records exist, but there is no lifecycle service, `/v1/plans` is still a
  contract placeholder, `triage.approval`/`approval_use` exist without an approval API, the
  control-event trigger expects target/parameters hashes the normal event store does not set,
  `build_finalized_action_log` covers only cases/evidence/shadow actions, and the control writer
  is still the Phase 0 stub. Migration head stays `0015`; Phase 5 will add `0016`.
- **Links/state:** linked the plan from `docs/implementation-plan.md` and `README.md`; updated
  the Phase 5 overview, next actions, branch-protection check list and known limitations in
  `progress.md`.
- **Decisions pending:** case uniqueness/reopening (partial active-case index), saga
  representation without new event types, decision API surface, approver-identity grant, plan
  hash scope, guardrail budget overrun, assisted go/no-go, valuation source and suppression
  semantics. They are recorded in plan §14 and must be signed off before implementation.
- **Checks:** relative-link check over the changed docs passed; `pytest -m contract` passed
  **34 tests** (292 deselected), including the documentation and OpenAPI contract tests. No
  source, migration, contract, schema, fixture or configuration changed, so the code suites were
  not rerun.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-07 — Phase 4 follow-ups: case persistence, innate artifact, task context, expiry/shrink

- **Case/evidence persistence:** `immune-eval detect --database-url` now records alarms, cases,
  evidence and shadow actions through `DetectionAlarmService` and the PostgreSQL case
  repository. `record` is idempotent by alarm ID and backfills cases for alarms saved by the
  earlier alarm-only path. Verified with `eval-demo-b`: 9 cases, 11 evidence cards, 11 alarms.
- **Hash-addressed innate artifact:** the static rule set now has a rule/threshold content hash
  (`32121b42…`), a registry manifest and a content-addressed file. Every innate alarm carries
  that artifact ID instead of `innate.v1`. The manifest is dataset-independent so repeat runs
  do not collide.
- **Task context adapter:** added `JsonTaskContext` under `adapters/wms`, supporting a list of
  `{run_id, task_id, gtin}` rows or a nested run/task mapping. `evaluate_detection` and
  `immune-eval detect --task-context` wire it into the substitution rule; missing context is
  explicitly degraded. Unit/integration tests cover the adapter and detector path.
- **Expiry/shrink truth and signals:** expiry-drift injections now carry physical and observed
  expiry truth parameters and emit a corrected-expiry receipt/putaway pair; recurring-shrink
  injections carry `shrink_units` truth and emit a post-shrink count. Innate detection reports
  `expiry_drift` on expiry changes and `recurring_shrink` on count shortfalls above the
  count-noise threshold. The simulator truth remains in `sim_truth.injection.parameters` and
  `physical_balance_event`; no event-contract change.
- **Schema correction:** migration `0015` widens the Phase 1 evidence/shadow reason-code
  constraints to include `expiry_drift`, `recurring_shrink` and `quantity_mismatch`; migration
  `0014` had left the old eight-value checks in place. Head is now `0015`; triggers and grants
  are unchanged.
- **Results:** demo 0.889 precision / 1.000 recall with 11/11 complete evidence cards; powered
  0.694 / 0.842 with expiry 30/30 and shrink 24/30; shifted 0.551 / 0.763. All eight injected
  archetypes match in the demo. The innate arm still wins; Stage 1/2 families remain disabled.
- **Checks:** Ruff/format clean; mypy 104 files; import-linter 6/6; 164 unit, 49 detection, 69
  DB, 256 non-DB, 44 eval, 2 recovery, 2 perf, 4 security and secret/dependency scans pass;
  migration head `0015`. The single `make verify-phase4` target was last run before these
  changes; re-run it for a combined final record.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-07 — Final Phase 4 gate re-run

- `make verify-phase4` passed again after the artifact read-model and content-hash fixes:
  158 unit, 10 property, 34 contract, 9 golden, 25 API, 43 detection, detection-perf
  (9.64 s), 43 eval, 2 recovery, 2 perf, 67 DB, 4 security, secret scan clean, `pip-audit`
  clean, migration head `0014` and the demo tournament.
- The Phase 4 Make target now reports Compose as verified separately instead of implying
  Docker is unavailable.
- Documentation and Makefile wording only; no schema or migration change. No commit made.

### 2026-12-07 — Live detection read models verified

- Rebuilt the API with the artifact read-model fix and verified the live Query endpoints:
  `/v1/runs/eval-demo-a/detectors` returned HTTP 200 with both baseline artifact rows and the
  active pointer on `b16b05081d5873ff00d5ec5fb5cb6ea1f76d67c3b7be01a1b33fd9a071532392`;
  `/v1/runs/eval-demo-a/alarms?limit=5` returned HTTP 200 with immutable evidence, feature
  window IDs, calibrated probabilities and templated reason codes.
- The older `ae52ee22…` configuration-only artifact remains listed as inactive; it is
  harmless and immutable. Detection cases are still not persisted by the CLI; `/v1/cases`
  will not show detection cases until the DB-aware case hook is added.
- Documentation evidence only; no source or schema change. No commit made.

### 2026-12-07 — Detection read-model fix for incomplete artifact rows

- The live `/v1/runs/eval-demo-a/detectors` endpoint returned 500 because DB tests had
  inserted `twin.detector_artifact` rows with `manifest_json = '{}'`; the read model assumed
  every row carried the full manifest. `PostgresDetectionAlarmRepository` now reads the typed
  artifact columns and `list_artifacts` filters incomplete manifests, so test rows cannot break
  the API.
- The baseline registry manifest now records the full `BaselineArtifact.artifact_id` as its
  `content_hash`; previously the registry stored the configuration-only manifest hash while
  alarms referenced the full baseline hash. The active pointer now matches the alarm artifact.
- Added regression coverage: artifact content-hash override, incomplete-manifest filtering,
  and a 67th DB test. The full DB suite now passes **67 tests**.
- Verified the fixed `/detectors` endpoint in-process with the PostgreSQL repository: HTTP 200
  with the active baseline artifact. The running API container must be rebuilt to pick up the
  fix (`docker compose up -d --build api`).
- No commit made.

### 2026-12-07 — Live Compose probes passed

- Verified the running `immune:phase4` stack: API `/healthz` returned `{"status":"ok",
  "service":"immune-api","version":"0.1.0","env":"demo"}`, `/readyz` returned
  `{"status":"ready","storage":"postgresql"}`, `/metrics` exposed `immune_detection_alarms_total`,
  `immune_detection_candidates_total`, `immune_detection_scoring_seconds`,
  `immune_detection_evidence_gaps_total`, `immune_detection_calibration_ece` and
  `immune_detection_active_artifact_age_seconds`, and UI `/healthz` returned
  `{"status":"ok","service":"immune-ui"}`.
- Compose is now recorded as **passed** for live health/metrics probes, not pending. The
  detection counters are zero because no detection run has been persisted through the database
  yet; alarm and detector read-model endpoints are live. The destructive `make compose-smoke`
  wrapper was not invoked, so the database volume was preserved.
- Documentation only; no source, schema or migration changed. No commit made.

### 2026-12-07 — Phase 4 gate passed

- `make verify-phase4` passed as a single target: Ruff/format, mypy (103 files), import-linter
  6/6, 157 unit, 10 property, 34 contract, 9 golden, 25 API, 42 detection, detection-perf
  (171 windows, 156 candidates, 155 results, 9.67 s), 43 eval, 2 recovery, 2 perf,
  migration-from-empty (head `0014`), 66 DB tests, 4 security tests, secret scan clean,
  `pip-audit` no known vulnerabilities and the demo tournament.
- The gate ran against the Compose PostgreSQL at `127.0.0.1:55432/immune`; the local
  throwaway cluster had already passed the same 66 DB tests and migration check.
- `immune:phase4` built successfully. Live Compose API/UI health probes were not recorded after
  the host-port conflict; Compose is therefore recorded separately as pending, which the Phase
  4 report explicitly allows. Re-run `docker compose up --build --wait` and probe
  `/healthz`, `/readyz`, `/metrics` and UI `/healthz` when the stack is up.
- Documentation only after the verification run; no source, schema or migration changed.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-06 — Phase 4 PostgreSQL verification and UTC normalization fix

- Fixed `PostgresTruthStore._ensure`: psycopg returns `timestamptz` in the session timezone;
  the adapter now normalizes aware values with `astimezone(UTC)` before the domain's
  `ensure_utc` validation. This was a pre-existing Phase 3 roundtrip bug exposed on a
  non-UTC host (`Asia/Colombo`), not a Phase 4 schema issue.
- Made the Phase 4 registry pointer test use a unique scope per run so repeated database runs
  are idempotent; the registry trigger still rejects family/scope mutation.
- Ran the PostgreSQL suite: **66 DB tests passed** against `postgres@127.0.0.1:55432/immune_test`,
  including the Phase 3 truth roundtrip and Phase 4 detection/registry/grant tests.
  `scripts/migrate_check.py` applied all migrations from an empty database and reached head
  `0014`.
- Re-ran Ruff/format (clean), mypy (103 files, clean) and the non-DB suite (**248 passed**,
  67 deselected).
- Compose and `make verify-phase4` as a single target were still not run in the agent shell
  (no Docker daemon or `make`); the equivalent DB checks now pass.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-06 — Phase 4 detection implementation

- **Configuration and dependencies:** added `configs/detectors/{baseline,families,calibration,tournament}.v1.yaml`,
  the powered `eval_calibration` v2 scenario (30 injections per archetype, 30 days, 80 SKUs),
  `eval_calibration_shifted.yaml` and `scikit-learn`/`scipy` to `pyproject.toml` and
  `uv.lock`.
- **Domain and detectors:** added `domain/detection.py` (`features.v2`, `DetectorResult`,
  immutable `DetectionAlarm`, artifact/registry/calibration/tournament values) and
  `detectors/`: innate rules, feature builder, hierarchical Gamma–Poisson/normal–normal
  baseline with MAD/delta variance floor, Stage 1 signals, seeded Isolation Forest/MCD/LOF,
  optional deterministic V-detector, candidate rate limiting and a detection pipeline.
- **Calibration, tournament, evidence:** added per-family Platt/isotonic-guarded calibration,
  `pi_case = max`, Brier/ECE/reliability bins, a Brier gate against the uncalibrated family
  prior, pre-registered arms and family disablement, negative controls, profile A/B commands,
  content-addressed artifacts, active pointers, promotion history and rollback. Evidence cards
  gained optional detector fields; Phase 1–3 cards keep their canonical bytes and golden hashes.
- **Application/persistence:** added `application/detection.py` (alarm/evidence/case factory,
  registry), `DetectionAlarmRepository` port, in-memory and PostgreSQL detection repositories,
  migration `0014` (`twin.baseline_profile`, `twin.detector_artifact`,
  `twin.detector_registry`, `twin.detector_promotion`, `twin.calibration`, `triage.alarm`)
  with least-privilege grants and immutability/pointer triggers.
- **Query/UI/reports:** added `/v1/runs/{run_id}/alarms` and `/v1/runs/{run_id}/detectors`,
  OpenAPI schemas, detector badges/alarm table in the UI, `immune-eval detect` and
  `artifacts/reports/detection/<run_id>/` JSON/Markdown/manifest/Parquet reports. Added
  Prometheus counters/histograms/gauges for alarms, candidates, scoring latency, ECE,
  evidence gaps and active-artifact age. Compose image tag is now `immune:phase4`.
- **Tests:** added domain/feature/innate/baseline/zoo/calibration/registry unit tests, a
  demo tournament + holdout-refusal integration test, API read-model tests, Phase 4 DB
  invariance/grant tests and a detection perf slice. Make/CI targets are `test-detection`,
  `test-detection-perf`, `detect-eval`, `detect-eval-powered`, `detect-eval-shifted`,
  `verify-phase4`, plus CI `detection`/`detection-perf` jobs.
- **Docs:** added ADR-0017/0018, `docs/detection.md`, `docs/phases/phase-4-report.md`; updated
  README, implementation plan, runbook, ADR index and the Phase 4 plan status.
- **Demo evidence:** `eval-demo-a` (dataset `ds-c11d7cd515d55e8eb691`, manifest
  `0c1a3a585637887e7eb3f9fd25f826de462288386ff71dee693d33e22d199d75`, truth
  `3bde28d6f09819ca173fb7ae26d15b00b89e32aa5c2112dbac8b90b372939a91`) produced injection-only
  precision 0.857 (0.487–0.974), recall 0.750 (0.409–0.929), 6 TP / 0 FP / 2 FN / 1 unresolved
  and 8/8 complete evidence cards. Innate recovered cold chain, duplicate serial, negative
  available, phantom receipt, substitution and wrong location; expiry drift and recurring
  shrink remain undetected. The tournament selected `innate_only` and disabled
  `residual_z`, `isolation_forest`, `mcd`, `lof`, `dwell_sequence` on the underpowered demo.
  Baseline artifact `b16b05081d5873ff00d5ec5fb5cb6ea1f76d67c3b7be01a1b33fd9a071532392`;
  feature schema `13b82e857cbbeff2f3268c610dce7ca0cb6887b11733126e7ef8fa42126e008a`;
  tournament pre-registration `1dcac6cf41c0c4d172982ad57a77d861f41fe3e196002cb1ecae136277ef5e53`.
- **Powered calibration:** `eval-calibration-a` (dataset `ds-825d20ada42c519aabf3`, manifest
  `a39f14409ab8bbd165492d5c79a9883a6b8f5da22dd864d72fbe5ddd79463f0f`, truth
  `99f87aa0a23879653daa8cd8f71fe15f27045128c1a057a563887fa783c14fb8`) ran 240 injected
  episodes (30 per archetype; the per-archetype minimum is met but the 300-episode overall
  target is not, so the run is labelled `underpowered=true` and the primary interval is
  exploratory): injection-only precision 0.621
  (0.559–0.680), recall 0.629 (0.566–0.688), 151 TP / 0 FP / 89 FN / 92 unresolved and 470/470
  complete evidence cards. The tournament again selected `innate_only` and disabled
  `residual_z`, `poisson_residual`, `isolation_forest`, `mcd`, `lof`, `dwell_sequence`.
  Phantom-receipt recall is only 8/30 and expiry drift/recurring shrink are 0/30; these are
  recorded limitations, not hidden results. Reports are in
  `artifacts/reports/detection/eval-calibration-a/`.
- **Shifted calibration:** `eval-calibration-b` (dataset `ds-96d5086c2b295b6284a8`, manifest
  `57dd408496501cfa4026d88b31c9abc7f3f11ab8abb9d8aadd9d12de6487fbf4`, truth
  `a0a68b04e0a74b843ff568666197f98875122e240530ca42b16ac20cb5be68bd`) produced precision
  0.520 (0.461–0.579), recall 0.583 (0.520–0.644), 140 TP / 0 FP / 100 FN / 129 unresolved,
  495/495 complete evidence cards, selected `innate_only`, and the same disabled families. It
  is reported separately from profile A; no holdout was read.
- **Checks run:** Ruff check/format clean; mypy clean (103 files); import-linter 6/6;
  `pytest -m 'not db and not compose'` **248 passed** (67 deselected); `pytest -m eval`
  **43 passed**; `pytest -m detection` **42 passed**; `pytest -m detection_perf -q -s`
  passed (171 windows, 156 candidates, 155 results, 11.06 s); `pytest -m security` 4 passed;
  secret scan clean. The demo and powered tournaments ran end to end in memory.
- **Not run:** PostgreSQL DB tests, `make migrate-check`, `make test-db-invariants`,
  `make verify-phase4` and Compose, because this shell has no PostgreSQL server, Docker daemon
  or `make`. The DB tests and migration are implemented; the report records the pending
  evidence explicitly.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-06 — Phase 4 detection implementation plan

- Added `docs/phases/phase-4-detection.md`: a complete Phase 4 execution plan covering all
  §6.1 innate rules, the versioned feature pipeline, hierarchical empirical-Bayes baselines,
  additional signals, the Stage 2 detector zoo, candidate-rate limits, per-family calibration,
  Brier/ECE/reliability reporting, the calibration-split tournament, immutable evidence cards,
  artifact registry and rollback, migration `0014`, Query/UI read models, tests, performance,
  risks and the Phase 5 handoff.
- Captured the Phase 3 carry-over explicitly: the powered calibration dataset gap
  (30 episodes/archetype), the sealed detection holdout, the 0.125 Phase 3 recall baseline,
  the 8.9-minute 400-SKU/172,801-tick measurement and the ~27-minute full-reference projection.
- Linked the plan from `docs/implementation-plan.md`, `README.md` and `progress.md`.
- Documentation only: no source, schema, migration, fixture or configuration change. No Phase 4
  code was started and migration head remains `0013`.
- Checks: relative-link validation over the changed docs and a docs-only review; no source,
  contract, schema or migration changed, so the code suites were not rerun.
- Follow-up: review/sign the plan, then start Wave 0 (ADR-0017/0018, tournament
  pre-registration, powered calibration dataset) before detector code.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-06 — Compose smoke-equivalent and PostgreSQL parity evidence

- Operator ran `docker compose up --build --wait` with the `immune:phase3` image: all seven
  services reported healthy, `migrate` exited successfully, and
  `docker compose run --rm migrate alembic current` printed `0013 (head)`.
- Live probes passed: API `/healthz` (`env=demo`), `/readyz` (`storage=postgresql`), UI
  `/healthz`, and `/metrics` with `immune_*` counters. `docker compose ps` correctly omits the
  one-shot `migrate` service after it exits.
- Ran the Phase 3 demo against Compose PostgreSQL with a fresh run ID:
  `storage=postgres`, 8 injections, 57 episodes, 3 cases, action-log
  `0f147860dfa333cdc84c80dec5d38b8c2bd2a1d641902ea4892d941204c376b0`, state
  `63e7cb6c84bceeb8cc132bc2b940d5d5845a91d96654b9729b802e1f51057ecd`.
- Replayed the same dataset in memory: identical action-log and state hashes, confirming
  in-memory/PostgreSQL parity on the Compose run.
- The `make compose-smoke` wrapper still was not invoked as a single target because the
  agent shell has no `make`; the operator ran the equivalent build/wait/probe steps. Note
  that the wrapper is destructive (`down -v`) and was not run against this database volume.
- No source, migration, contract or test semantics changed.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-06 — Compose Phase 3 image build and health verification

- Rebuilt the stack with `docker compose up --build --wait`; `immune:phase3` built
  successfully and all seven services reached healthy state: postgres, migrate, api, worker,
  control-writer, simulator and ui.
- Probed the live stack: API `/healthz` returned `{"status":"ok","service":"immune-api",
  "version":"0.1.0","env":"demo"}`; `/readyz` returned `{"status":"ready",
  "storage":"postgresql"}`; UI `/healthz` returned `{"status":"ok","service":"immune-ui"}`;
  `/metrics` served the Prometheus exposition.
- The `migrate` container exited successfully after applying/confirming revision `0013`.
  The database volume was preserved.
- Ran the Phase 3 demo through the Compose PostgreSQL:
  `immune.eval demo --run-id eval-compose-a --database-url ...` reported `storage=postgres`,
  8 injections, 57 episodes, 3 cases, action-log
  `51304266fe189e070a9ae5077f00c8abf7f5a0ebfc3e4e992db4f1a872cfc5dc` and state
  `5b3dece8162cfca6607b9acb4115288f559468617a891fe56ea00743a70ed45e`, with JSON/Markdown/
  matches/manifest reports under `/tmp/eval-compose/`.
- The `make compose-smoke` wrapper was still not invoked as a single target (no `make` in the
  agent shell); the same build, wait and probe steps were run directly.
- Documentation only after the build; no source, migration, contract or test semantics
  changed.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-06 — Compose image tag for migration 0013

- `docker compose up` reused the cached `immune:phase0` image, so `migrate` could not locate
  revision `0013` even though the persisted Compose database was already at `0013` (the host
  verification run applied it through the published port).
- Changed the Compose image tag to `immune:phase3` so a cached older image is not silently
  reused; added a `--build` note and migration-mismatch troubleshooting to `README.md` and
  `docs/runbook.md`.
- No application, migration, contract or test semantics changed.
- Checks not rerun for source (none changed); the fix is a Compose tag/doc change. Rebuild
  with `docker compose up --build --wait` or `docker compose build --no-cache migrate`; do not
  delete `immune-pgdata` unless a reset is intended.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-06 — Phase 3 evaluation spine implementation

- **Domain and config:** added `domain/evaluation.py` (archetypes, injections, episodes,
  physical mutations/balances, scenarios, noise, tolerances, budget and split policies) and
  `configs/eval/{tolerances,budget,splits}.v1.yaml`,
  `configs/noise/{profile-a,profile-b,profile-clean}.v1.yaml`,
  `configs/scenarios/{eval_demo,eval_calibration,eval_legitimate,eval_detection_holdout}.yaml`.
- **Simulator:** added `adapters/simulator/world.py`: deterministic SimPy physical world,
  separate observed scan layer, opening-balance events, missing/delayed/duplicate/wrong scans,
  source outages and heartbeats, all eight archetypes, legitimate-pattern set and zone/bin
  topology. The simulator never emits ticks or writes engine schemas.
- **Truth:** added `eval/truth.py` (injection episodes, tick-grid physical/observed sweep,
  deduplication, truth hash) and migration
  `migrations/sim_truth/versions/0013_evaluation_truth.py` with `run`, `physical_balance`,
  `physical_balance_event`, `injection`, `episode`, `dataset_manifest`, immutability triggers,
  least-privilege grants and no cross-schema FKs. Added
  `adapters/db/truth.py` and `eval/truth_store.py`.
- **Datasets and manifests:** added `eval/dataset.py`, `eval/parquet.py`, `eval/manifest.py`
  additions (`DatasetManifest`, `ReportManifest`, file/truth hashes), cached generation and
  committed `contracts/eval/*.schema.json`. Parquet uses DuckDB in this runtime because
  pyarrow fails with the sandbox OpenSSL/`hashlib` build; the Parquet artifact contract is
  unchanged.
- **Matcher/metrics/baseline:** added `eval/cases.py`, `eval/matcher.py`, `eval/metrics.py`,
  `eval/stats.py` (Wilson and cluster bootstrap), `eval/controls.py`, `eval/baseline.py`
  (ABC A/B/C, blind count, equal budget) and `eval/splits.py` (sealed holdout guard).
- **Harness/reports/CLI:** added `eval/harness.py` (in-memory and PostgreSQL), `eval/report.py`
  (JSON/Markdown/matches/report manifest), `eval/query.py` (DuckDB), `eval/cli.py` and the
  `immune-eval` console script. `EventTimeRunner` gained optional `commit_interval_ticks` and
  `canonical_order`; the harness uses 0 and canonical replay, commits once at the end, and
  checks alarms against canonical state. Dataset load replays at occurrence time so clock
  ticks cannot overtake earlier data events. This fixed a no-case canonical-replay bug and
  brought the seven-day slice to 2.39 s (0.437 ms/event) and the 120-day 400-SKU/172,801-tick
  run to 534.3 s (8.9 min).
- **Make/CI/ignore:** added `eval-dataset`, `eval-demo`, `eval-demo-db`, `eval`,
  `eval-report`, `eval-perf`, `test-eval`, `test-eval-perf` and `verify-phase3`; added CI
  `eval` and `eval-perf` jobs; ignored `artifacts/`.
- **Docs:** added ADR-0015/0016, `docs/evaluation.md`, `docs/power-analysis.md`,
  `docs/simulator-fidelity.md`, this report and links from README/implementation plan/
  determinism/ADR index. Updated `docs/phases/phase-3-evaluation-spine.md` status.
- **Tests:** simulator determinism/missing-scan/archetypes/legitimate set/outage/noise
  recovery; truth tolerance/negative-available/injection contract/truth hash; matcher
  exact/zone/grace/FPs/unresolved/superseded/provisional/determinism/intervals; baseline
  schedule/equality; dataset reproducibility/cache/manifest/holdout/query; report
  JSON/Markdown/matches/manifest/truth-leakage; DB truth schema/grants/immutability/no-FK/
  roundtrip/parity; seven-day perf slice.
- **Verification:** Ruff clean; mypy 89 files; import-linter 6/6; 205 non-DB tests passed
  (64 deselected: 63 DB + 1 Compose); 43 eval tests passed; 63 DB tests passed against
  PostgreSQL 16 on port 55432; seven-day eval 2.39 s (0.437 ms/event including ticks); a 120-day 400-SKU/172,801-tick run took 534.3 s (8.9 min), inside the 10-minute target; the full ~720k-event reference workload projects to ~27 min and is the recorded finding;
  migration from empty reached head `0013`; in-memory/PostgreSQL parity produced action-log
  `9210f89f8577458a2c265ca727824eadc1fd8f1d3e2ee2a36f34ffc21b6439a5` and state
  `ceabfb19374d3489e8625e08fb9eba0ea85d26ab943c3b0131ba672eff598747` for both; demo report
  action-log `3b9d5f92a13036fdd9b203d2c29cfc596f506455fb771c1ffb6f78b105b0b15f` and state
  `af75a7f33e4d641bd86c103e403d45356848841b1d7c990b3434dfe27d1f8c6b`; detection holdout
  `ds-c879e431951359d8873f` sealed with `SEAL.json` and access log and no metrics; 4 security
  tests passed, secret scan clean, `pip-audit` no known vulnerabilities.
- **Not run:** `make verify-phase3` and `make compose-smoke` as single targets (no `make` or
  Docker in the agent shell). The direct equivalents are recorded in the Phase 3 report.
  Compose is explicitly not claimed.
- **Findings:** Phase 3 detection recall is 0.125 because only the phantom-receipt path opens
  cases; Phase 4 detectors are required. The demo does not meet the pre-registered 30
  episodes/archetype power target. Cold-chain and expiry truth are injection-only. The
  120-day 400-SKU/172,801-tick run took 534.3 s (8.9 min); the full ~720k-event reference
  workload is a recorded finding (~27 min projected).
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-06 — Phase 3 evaluation-spine implementation plan

- Added `docs/phases/phase-3-evaluation-spine.md`: a complete Phase 3 execution plan covering
  the SimPy physical/observed simulator, all eight failure archetypes, noise profiles, sealed
  `sim_truth` tables and migration `0013`, truth episodes, Parquet datasets and manifests, the
  deterministic case-to-episode matcher, precision/recall/latency/uncertainty metrics, the ABC
  baseline and equal-budget comparison, splits and holdout sealing, simulator fidelity,
  reports, CLI/Make targets, tests, sequencing, risks and the Phase 4 handoff.
- Linked the plan from `docs/implementation-plan.md` and `README.md`.
- Documentation only: no source, schema, migration, fixture or configuration change. No
  Phase 3 code was started and migration head remains `0012`.
- Checks: relative-link validation over the changed docs passed; the existing documentation
  contract test passed. No source, contract, schema or migration changed, so the code suites
  were not rerun.
- Follow-up: review/sign the plan, then start Wave 0 (ADR-0015/0016 and split definitions).
  Close the Phase 2 kill/BOUND follow-ups or record a waiver before generating the detection
  holdout.

### 2026-12-06 — PostgreSQL and live API verification for Phase 2

- Ran the Phase 2 reference scenario against the running Compose PostgreSQL:
  `demo_phase2 --database-url` produced the same action-log hash
  `7d45d22e…190567` and state hash `79212628…125d85` as in-memory, with p95 3.503 ms/event.
- `scripts/migrate_check.py` applied every migration from an empty database to head `0012`.
- `pytest -m db tests/integration/db` passed **55 tests**, including Phase 2 adapter parity,
  normalized twin rows, corrections and grants.
- Probed the live stack: API `/healthz`, `/readyz`, `/metrics`, UI `/healthz`, plus
  `/v1/runs/{id}/watermarks`, `/corrections`, `/cases` and `/metrics` all returned 200.
- Fixed `/metrics` to prefer the Phase 2 runtime metrics loader over the Phase 1 loader, and
  extended `PostgresStateRepository.load_run_metrics` to read the Phase 2 columns. The live
  API needs a rebuild (`docker compose up -d --build api`) to pick this up.
- Updated `docs/phases/phase-2-report.md`, `progress.md` and the Phase 2 gate status.
- Remaining: literal kill-between-snapshot-and-cursor fault injection, `BOUND_EXCEEDED` path,
  `make verify-phase2`/`compose-smoke` wrappers, and branch protection. No commit made.

### 2026-12-06 — Compose host PostgreSQL port conflict fix

- Changed the Compose Postgres host mapping from fixed `127.0.0.1:5432:5432` to
  `127.0.0.1:${POSTGRES_PORT:-55432}:5432`, matching the repository's local PostgreSQL
  convention and avoiding a conflict with a host server on 5432.
- Added `POSTGRES_PORT=55432` and updated the host `IMMUNE_DATABASE_URL` example in
  `.env.example`; documented the override in `README.md`.
- No application, contract, migration or test semantics changed. The container-internal
  database URL remains `postgres:5432`.
- Checks: Compose YAML parses; the Compose config test remains Docker-dependent and was not
  rerun here. No commit made.

### 2026-12-06 — Phase 2 event-time twin implementation

- **Freeze:** added `contracts/events/v1-freeze.json`, `scripts/freeze_events.py`, the
  freeze-drift test and ADR-0011. Added optional `serial` to the event envelope before the
  freeze and regenerated every committed event schema. The contract is now frozen; future
  changes need a version bump and an upcaster.
- **Policy:** added `configs/policy/sources.v1.yaml`, `configs/policy/obligations.v1.yaml` and
  `application/phase2_policy.py` with version strings and a content hash.
- **Time:** added `application/clock.py` (deterministic tick planner and clock-owned tick
  emission), tick/source policies, `SourceState`, `SourceGap` and per-source/global watermarks
  in `domain/twin_v2.py` and `application/event_time.py`. Added ADR-0012.
- **Twin:** added `domain/twin_v2.py` with all §5.2 quantity semantics, normalized balances,
  serials, allocations, lots, locations, SKUs, task references, confidence, graph edges,
  generalized obligations (putaway, return inspection, count decision and QA hold), serial
  handling, as-of replay and the `twin.v2` state hash. Added migration
  `0011_twin_normalized` and ADR-0014.
- **Corrections and recovery:** added late/out-of-order/correction classification, supersession
  chains, control-target rejection (`ControlCorrectionRejected`), bounded replay records,
  promotion/supersession, versioned feature windows and snapshot checkpoints. Added migration
  `0012_phase2_recovery`, ADR-0013 and the in-memory/PostgreSQL runtime store.
- **Cases/evidence:** added canonical evidence fields (`state_basis`, `state_hash_version`,
  `feature_window_ids`, canonical revision/finalization), promotion and supersession in
  `application/cases_v2.py`, and the finalized-only action-log scope in
  `application/action_log.py`.
- **Scenario/demo:** added `configs/scenarios/phase2_disorder.yaml`,
  `adapters/simulator/phase2.py` and `adapters/demo_phase2.py`; the scenario exercises a late
  superseding correction, out-of-order move, two phantom receipts and a receiving-source
  outage. Added `make demo-phase2` / `make demo-db-phase2`.
- **Query/UI:** added `/v1/runs/{run_id}/watermarks`, `/v1/runs/{run_id}/corrections`, Phase 2
  metrics, case/evidence basis fields, the expanded Query OpenAPI contract and the UI gap/basis
  markers.
- **Verification:** added freeze, clock/watermark, projection, promotion/supersession,
  determinism, scenario, API, recovery and perf tests; pinned the Phase 2 golden hashes;
  extended DB tests and migration checks to head `0012`.
- **Docs/tooling:** added `docs/phases/phase-2-report.md`, ADR-0011–0014, determinism and
  event-contract updates, README/Makefile/CI recovery and perf jobs.
- Checks run: Ruff check/format, mypy (69 files), import-linter 6/6, `pytest -m 'not db and not
  compose'` 161 passed (56 deselected: 55 db + 1 compose; 217 collected), recovery 2 passed,
  perf 1 passed, Phase 2 demo. Phase 2 hashes: state
  `792126287ec935aa5f72c1ac0ed0b46fe4cea1b1660ba52d9bc770fcae125d85`, action log
  `7d45d22e3fb3738afa6071683ed40a12673ee9278a149298dc44cbd7aa190567`.
- **Not run:** PostgreSQL migrations/DB tests, `make demo-db-phase2`, Compose smoke and the
  literal kill-between-snapshot-and-cursor test; this environment has no PostgreSQL server,
  Docker daemon or `make`. The Phase 2 report records this explicitly.
- **No commit made** (no explicit commit request; AGENTS.md rule).

### 2026-12-01 — Phase 2 implementation plan

- Added `docs/phases/phase-2-twin-and-time.md`: the Phase 2 execution plan covering the
  event-contract freeze gate, two clocks and deterministic ticks, per-source watermarks and
  source health, the normalized twin and full obligation matching, corrections and
  supersession, snapshots/recovery/notification polling, versioned feature windows,
  Query/UI state basis, observability and the performance/recovery test plan. It includes
  work item IDs, deliverable and exit gates, test IDs, sequencing, risks and the Phase 3
  handoff.
- Linked the plan from `docs/implementation-plan.md` and `README.md`.
- Documentation only: no source, test, contract, migration or configuration change. No
  event schema was frozen and no Phase 2 code was started.
- Checks: relative-link validation over the changed docs passed; `make lint` passed. The
  Python test suites were not rerun because no Python or contract file changed.
- Follow-up: start with FZ1 (freeze v1 and commit `contracts/events/v1-freeze.json`) before
  any twin change. The Phase 2 gate remains unmet until `docs/phases/phase-2-report.md`
  exists with evidence.

### 2026-12-01 — Progress accuracy: Phase 1 is committed

- Corrected the `Working tree` header, which still read "Phase 1 implementation
  uncommitted (no commit requested)". Phase 1 landed as `9f24d47`
  (`feat(phase1): add phantom-receipt vertical slice`) on branch `dev`; the working tree is
  clean. The historical change-log entries are left unchanged and stay accurate as written.
- Documentation only: `progress.md`. No source, test, contract, migration or configuration
  change.
- Checks not re-run: no code touched, so the Phase 1 suites were not repeated. The recorded
  Phase 1 evidence still stands as of `9f24d47`.
- Follow-up: branch protection for the nine CI required checks is still not enabled and
  cannot be set from this environment (`gh` is not installed; `origin` has only `main`).
  `dev` has no upstream either.

### 2026-12-01 — Phase 1 vertical slice

- Added the deterministic phantom-receipt scenario (`configs/scenarios/phantom_receipt.yaml`)
  with separate physical and observed layers, UUIDv5 identifiers, a simulator-backed clock
  and ingestion through `EventIngestionService`.
- Added the minimal twin projection (`domain/twin.py`): receipt/putaway balances,
  `available = on_hand − allocated`, putaway obligations with deadline/tolerance/partial
  close, source health and overdue classification.
- Added the innate rule `phantom_receipt → overdue_putaway` (`domain/innate.py`) and case,
  evidence and shadow-control use cases (`domain/cases.py`, `application/cases.py`).
  Evidence and shadow records are immutable; shadow records explicitly reserve/consume no
  approval and call no WMS.
- Added `application/scenario.py` with snapshot/cursor recovery, action-log hashing and a
  replay summary; `adapters/demo.py` and `make demo` / `make demo-db`.
- Extended the Query API with `/v1/cases`, `/v1/cases/{id}`, `/v1/cases/{id}/evidence` and
  `/v1/runs/{run_id}/metrics`, and upgraded the UI to a Query-API-only queue/detail page.
- Added gateway rejection records (body hash + enumerated reason, no payload), injectable
  case/state repositories, and pipeline metrics.
- Added migration `0010_phase1` (twin aggregate state, immutable evidence, shadow actions,
  run metrics, case evidence columns) with least-privilege grants and immutability triggers.
- Extended in-memory and PostgreSQL repositories, including cursor/run metrics and
  idempotent evidence per obligation.
- Added ADR-0010, the Phase 1 report, determinism notes, README/Makefile targets and tests.
- Checks: `make lint`, `make typecheck` (clean cache), `make test-imports`, 130 non-database
  tests, 52 database tests, `make migrate-check` (head `0010`), 4 security tests, secret scan,
  `pip-audit`, Compose config test. In-memory and PostgreSQL demos both produced action-log
  hash `5ed4125ffea4c66b2f9650591db8e1bfa1869b3d1a3957d1b44907f82e41708f`.
- Docker Compose smoke was not run: the Docker daemon is unavailable in this environment.
- No commit made (no explicit commit request).

### 2026-12-01 — Typecheck CI follow-up: remove stale-cache-dependent ignore

- Removed `# type: ignore[arg-type]` from the `EventAdapter` construction. With
  `TypeForm(EventDiscriminated)` and a clean mypy cache, the adapter type-checks without
  suppression; the ignore was an artifact of a stale local cache.
- Verified from a clean cache: `rm -rf .mypy_cache && make typecheck` → success.
- Checks: Ruff clean; contract suite passed (31 tests).
- No commit made (no explicit commit request).

### 2026-12-01 — Typecheck fix for the discriminated event adapter

- Wrapped the event-union `Annotated[...]` in a named `TypeAlias` and `TypeForm(...)` in
  `src/immune/domain/events.py`, satisfying mypy's `TypeForm` recognition while keeping
  Pydantic's runtime discriminator behaviour.
- No contract or runtime schema change: the generated `events.v1.schema.json` is unchanged.
- Checks: `make typecheck` passed; Ruff clean; non-database suite passed (104 tests).
- Commit: `fix(domain): make event union adapter type-check under mypy`.

### 2026-12-01 — Agent workflow and progress tracking

- Added `AGENTS.md`: mandatory progress updates, no-commit-unless-asked rule, verification
  and safety expectations for coding agents.
- Added this `progress.md` as the living project state and change log.
- Linked the agent workflow and progress log from `README.md` and `CONTRIBUTING.md`.
- No production code changed. No commit made (explicit no-commit rule).
- Checks: `make lint` passed; documentation links/files verified; full gate not re-run
  (documentation-only change).

### 2026-12-01 — Phase 0 foundation (commit `ecb6e60`)

- Repository scaffold: Python 3.12, `uv` lock, Ruff, mypy, pytest/Hypothesis, pre-commit,
  Makefile, import-linter rules.
- Strict event contract for 19 types, generated JSON Schema with drift checks, fixtures,
  idempotency/correction rules and N-1 harness.
- Gateway and Query OpenAPI skeletons with cursor pagination and RFC 7807 errors.
- Domain primitives, aggregate keys, the seven ports, in-memory adapters, clock/WMS/simulator
  stubs and PostgreSQL adapter skeletons.
- RFC 8785 canonical JSON, SHA-256 hashing, seed control, golden fixtures, mutation tests and
  a run-manifest skeleton.
- PostgreSQL baseline: per-module Alembic chain, normalized event log, decision columns,
  snapshots/archive/retention metadata, approval and approval-use invariants, control-event
  guard, append-only audit hash chain, approver identity isolation, roles and grants.
- Runtime: `/v1/events` with idempotency, `/healthz`, `/readyz`, `/metrics`, structured logs,
  explicit demo auth, worker/control-writer/simulator stubs and UI placeholder.
- CI workflow, multi-stage non-root image, seven-service Compose skeleton and smoke script.
- ADR-0001–0009, event-contract guide, determinism note, threat model and Phase 0 report.
- Verification: `make verify-phase0` passed; 155 tests; migrations head `0009`; Compose smoke
  and all health probes passed; secret scan and dependency audit clean.
