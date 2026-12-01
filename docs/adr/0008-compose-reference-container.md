# ADR-0008 — Compose skeleton and reference container

- **Status:** Accepted
- **Date:** 2026-12-01
- **References:** architecture §3.5, §11.5; `compose.yaml`, `Dockerfile`

## Context

The demo must start with one command on a developer laptop and work offline at runtime.
Determinism claims are scoped to a pinned reference container. The Phase 0 skeleton must
prove process boundaries and health checks without implementing stock-changing behaviour.

## Decision

- **One image, many commands:** PostgreSQL, migrations, API, worker, control writer,
  simulator and UI use one pinned `python:3.12.7-slim-bookworm` image (multi-stage build,
  `uv` lock file, non-root user `10001`). Compose overrides only the command.
- **Services:** `postgres`, `migrate` (one-shot), `api`, `worker`, `control-writer`,
  `simulator`, `ui`. All ports bind `127.0.0.1`. PostgreSQL uses a named volume.
- **Health:** every long-running service has a health check; `api` gates on migration
  completion and probes `/readyz`; workers write a heartbeat file checked by a Python
  healthcheck; the UI exposes `/healthz`.
- **Phase 0 behaviour:** worker idles, control writer is in shadow mode with no WMS
  credentials, simulator emits nothing, UI is a placeholder. No service changes stock.
- **Determinism:** `PYTHONHASHSEED=0` and single-thread BLAS variables are set in the image
  and CI. The reference container is the reproducibility boundary; outside it, agreement is
  within documented tolerances.
- **Secrets:** only a documented localhost demo password is committed via `.env.example`.
  Pilot secrets come from an external secret manager.

## Consequences

- `docker compose up --build --wait` is the demo smoke path; `make compose-smoke` starts,
  probes `/healthz`, `/readyz`, `/metrics` and the UI, then tears everything down.
- A service that needs different credentials must be a separate process, not a Compose
  flag.
- The image is rebuilt from the lock file; no dependency installation at runtime.
