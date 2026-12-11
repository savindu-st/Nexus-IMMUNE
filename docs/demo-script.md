# IMMUNE Demo Script — 10 Minutes

This is the reviewer path. It uses the committed demo, not a personal branch. Expected outputs
are described; the exact hashes depend on the committed code and are recorded in the Phase 8
report. The demo works offline.

## 1. One command (2 minutes)

```bash
git clone <repo> immune && cd immune
cp .env.example .env
docker compose up --build --wait
```

Expected:

- postgres, migrate, seed, api, worker, control-writer, simulator, maintenance and ui settle;
  migrate exits at `0019 (head)`.
- API `/healthz` and `/readyz` return 200; `/metrics` exposes `immune_*`.
- The React UI at `http://127.0.0.1:8501/` shows a populated queue; the BFF `/healthz`
  returns 200 and the console assets are self-hosted.

If the queue is empty, wait for the seed/player and the worker; do not run SQL.

## 2. Open a case (1 minute)

Click a case in the queue.

Expected:

- provisional/final badge, case key, status, first/last seen, finalization and canonical
  revision;
- severity, priority, action, execution mode and approval reference/role/due;
- evidence cards with reason code, detector family, π, baseline, shrinkage, state revision,
  aggregate version, state hash, GTIN/location/lot/qty and deadline;
- linked plan and recent audit entries.

Say: "This is the evidence a human needs. The console is read-only for stock-changing
decisions."

## 3. Open a plan (1 minute)

Follow the linked plan or `/v1/plans?run_id=...`.

Expected:

- shift, revision, policy version/hash, plan hash;
- capacity math (controller/QA/supervisor/alert reserve/overrun);
- selected, deferred and suppressed items with reason codes, priority, minutes, expiry and
  guardrail/near-tie markers;
- a revision links to its predecessor; old plans are immutable.

## 4. Approve/reject through the explicit API (1 minute)

The console does not approve. Use the API/CLI path with an approver reference and an
idempotency key:

```bash
curl -sS -X POST localhost:8000/v1/cases/<case_id>/decision \
  -H 'Content-Type: application/json' \
  -H 'X-Immune-Demo-Role: controller' \
  -H 'X-Immune-Demo-Approver-Ref: reviewer-1' \
  -H 'Idempotency-Key: demo-decision-1' \
  -d '{"decision":"approve","plan_id":"<plan_id>","action_level":"L3","action_type":"quarantine","expected_case_version":<version>}'
```

Expected: the approval is bound and single-use, separation of duties applies, the control
writer records shadow state, and the audit view shows the entries. In shadow mode no stock
changes.

## 5. Play a scenario (1 minute)

Open `/scenarios`. Start, pause, resume and reset. The offset and status update.

Expected:

- start/pause/resume/reset are audited and idempotent;
- reset starts a new run id and does not delete events or audit rows;
- profile A and profile B are separate scenarios; the Phase 7 profile-B shift finding
  (11.68 points) is not merged into a combined claim.

## 6. Learning panel (30 seconds)

Open `/learning`.

Expected: mode, policy/config hash, fitness (count and cost), signature memory, checkpoints,
censoring, audit coverage and IPW recall when a shift is selected. The result is labelled
**exploratory**; the learning holdout is sealed and no learning lift is claimed.

## 7. Audit (30 seconds)

Open `/audit`.

Expected: `audit_chain_ok=true`, `audit_anchor_ok=true` after an anchor exists, the head hash,
the latest anchor and the entry list. A tampered anchor/head shows an incident banner. If no
anchor exists yet, the page says so; that is not a chain failure.

## 8. WMS adapter (1 minute)

Run the fake-WMS evidence:

```bash
make test-wms
uv run python scripts/phase8_assisted_shadow.py
```

Expected: success, timeout, lost acknowledgement, duplicate, 5xx, 409, 401 and malformed
responses are covered; a retry never double-writes; query-before-retry resolves a lost
acknowledgement. The harness records zero unapproved writes, 100% evidence cards, shadow/
assisted parity, one external write and `real_site_shadow: not_run`.

Say: "Real-WMS assisted writes remain NO-GO until a real-site shadow period and a superseding
ADR."

## 9. Pilot profile (1 minute)

```bash
bash scripts/pilot_tls_cert.sh
docker compose -f compose.yaml -f compose.pilot.yaml --profile pilot --profile ops up -d --build --wait
curl -kfsS https://localhost:8443/healthz
```

Expected: OIDC bearer tokens are required; the demo header is refused; RBAC and separation of
duties hold; TLS/HSTS/CSP are set; secrets come from mounted files; missing secrets fail
closed; the app is not publicly exposed.

## 10. Runbook drills and final checks (1 minute)

```bash
make runbook-drills
make phase8-shadow
make eval
make verify-replay
make verify-phase8
```

Expected: local drills pass; Docker/managed drills are `pass` or `not_run`; `eval` writes the
demo evaluation report; replay hashes match; the Phase 8 gate prints its completion line.

## What not to say

- Do not claim the detector is production-ready: precision **0.665049** failed the Phase 7
  gate and count efficiency **−33.86%** failed.
- Do not merge profile A and B or hide the **11.68-point** shift finding.
- Do not claim learning lift; the holdout is sealed and the result is exploratory.
- Do not claim the **4,378.983 s** reference workload meets the 600 s target.
- Do not claim real-WMS production readiness. The adapter is contract-verified against a fake
  WMS only.
- Do not claim managed PITR or the deferred load/Docker chaos drills were exercised here.
