# ADR-0032 — Real-WMS read/write adapters (Phase 8)

- **Status:** Accepted
- **Date:** 2026-12-09
- **Scope:** Phase 8 WMS boundary; fake WMS and real-site evidence
- **References:** architecture §7.5, §11.3; ADR-0006, ADR-0021, ADR-0022, ADR-0037;
  `docs/pilot/assisted-mode.md`

## Context

Phase 5 verified the approval and control saga only against an in-memory stub. Phase 8 adds a
real HTTP boundary for task context and stock commands. No real WMS site is available in this
environment, so the adapter contract is verified against a deterministic fake WMS and a real
site is recorded `not_run`.

## Decision

1. **Read adapter.** `HttpTaskContext` implements the existing `TaskContext` protocol:
   `GET {base}/tasks/{task_ref}` returns `{"expected_gtin": "..."}`. It uses a bearer token
   from the `SecretProvider`, connect/read timeouts, bounded retries on 429/5xx with jitter, a
   TTL cache and TLS verification on. 404/401/403/timeout/malformed responses return `None`
   and set an explicit degraded flag. No task reference, GTIN or response body is logged.
2. **Write adapter.** `HttpWmsWriter` implements the existing `WmsWriter` port. It sends
   `POST {base}/stock-commands` with the command's stable `Idempotency-Key` and a bearer
   token, and queries `GET {base}/stock-commands/{key}` before any retry. A 2xx/`applied` is
   `APPLIED`; 202/`pending` is `PENDING`; 409 queries and maps; 5xx/429 retry within policy
   then `UNKNOWN`; a timeout, reset or malformed body is `UNKNOWN`; 401/403 is `FAILED` with
   no retry. A retry never double-writes because the external key is stable and the query
   resolves a lost acknowledgement.
3. Keep `JsonTaskContext` and `StubWmsWriter` for offline demo and tests. The port is not
   changed; query-before-retry lives inside the adapter.
4. The real-WMS decision remains **NO-GO** until a real-site shadow period supplies the same
   evidence as the fake-WMS harness and a superseding ADR is signed.

## Consequences

- `tests/fixtures/fake_wms.py` covers success, timeout, lost acknowledgement, duplicate
  delivery, 5xx, 409, 401 and malformed responses. `make test-wms` is a CI gate.
- The control path, approval binding and database trigger are unchanged.
- A real-site connection is configuration only after ADR-0037 is superseded; omission of
  credentials cannot enable writes.
