# Pilot Deployment

## Topology

```text
 reviewer/operator ──TLS──► Caddy proxy (:8443) ──► UI (:8501) / API (:8000)
                                                └─► PostgreSQL (managed)
 API/worker/control-writer ──► managed PostgreSQL
 control-writer ──► WMS (shadow by default)
 maintenance ──► archive volume, audit anchor sink
 Prometheus/Grafana ──► API /metrics
```

One instance, one warehouse. The application binds localhost; the proxy is the only published
port. The demo services (`seed`, `simulator`) are disabled in the pilot overlay.

## Prerequisites

- Docker Engine with Compose v2 on the pilot host, or an equivalent Kubernetes runner.
- Managed PostgreSQL 16 with a maintenance/audit credential separation.
- An OIDC issuer with RS256 or ES256 tokens, an audience and a JWKS endpoint or mounted file.
- A TLS certificate/key for the proxy.
- Secrets from a managed secret manager, mounted as files (`IMMUNE_<NAME>_FILE`) or injected
  as environment variables.
- Optional: a WMS endpoint and a token for shadow/assisted evaluation.

## Required configuration

```text
IMMUNE_ENV=pilot
IMMUNE_AUTH_MODE=oidc
IMMUNE_DATABASE_URL
IMMUNE_MAINTENANCE_DATABASE_URL
IMMUNE_AUDIT_DATABASE_URL
IMMUNE_OIDC_ISSUER
IMMUNE_OIDC_AUDIENCE
IMMUNE_OIDC_JWKS_URL or IMMUNE_OIDC_JWKS_FILE
IMMUNE_OIDC_ROLE_CLAIM=roles
IMMUNE_WMS_BASE_URL
IMMUNE_WMS_TOKEN_FILE or IMMUNE_WMS_TOKEN
IMMUNE_TLS_CERT_FILE
IMMUNE_TLS_KEY_FILE
IMMUNE_SECRET_BACKEND=file
IMMUNE_SECRET_DIR=/run/secrets
IMMUNE_CONTROL_MODE=shadow
IMMUNE_QUERY_TOKEN_FILE=/run/secrets/query_token   # console -> API bearer (OIDC)
```

`IMMUNE_ENV=pilot` requires `IMMUNE_AUTH_MODE=oidc`. A missing required secret fails startup.
Real-WMS writes are not enabled by configuration alone; ADR-0037 keeps them NO-GO until a
real-site shadow period and a superseding ADR.

## Deploy

```bash
bash scripts/pilot_tls_cert.sh                     # local/self-signed only
docker compose -f compose.yaml -f compose.pilot.yaml \
  --profile pilot --profile ops up -d --build --wait
docker compose -f compose.yaml -f compose.pilot.yaml run --rm migrate
docker compose -f compose.yaml -f compose.pilot.yaml ps
```

Probe:

```bash
curl -kfsS https://<host>:8443/healthz
curl -kfsS https://<host>:8443/readyz
curl -kfsS https://<host>:8443/metrics | head
curl -kfsS -H "Authorization: Bearer $TOKEN" https://<host>:8443/v1/cases?run_id=$RUN
```

Expected: `/healthz` ok; `/readyz` reports `postgresql`; `/metrics` exposes `immune_*`; the API
returns 401 without a token, 403 for a role without access and 200 for a permitted role.

## Migration, rollout and rollback

1. Back up the database (`scripts/pilot_backup.sh`) or confirm a PITR restore point.
2. Run `alembic upgrade head`; the expected head is `0019`.
3. Start the new images; the proxy health check gates traffic.
4. Probe the queue, audit verify and scenario-free pages.
5. If a probe fails, stop the new services and redeploy the previous image. If a migration must
   be reverted, restore from the verified backup/PITR point and reapply the previous revision.
   Do not hand-edit `alembic_version`.

The projection swap is a separate maintenance-window operation; it is not part of the image
rollout.

## Day-2 operations

- Keep the worker, control writer and maintenance service supervised; check heartbeats.
- Keep retention dry-run by default. Apply with the maintenance credential on a schedule.
- Anchor the audit head daily; configure an external sink for the pilot.
- Review approvals/SLA, dead letters, WMS unknown/reconciliation and WMS errors every shift.
- Rotate OIDC and WMS secrets by updating the mounted secret and restarting the affected
  service. Never log the value.
- Run the drills in the runbook on their schedule; record `pass` or `not_run`.

## Kubernetes/Helm path

See [kubernetes-path.md](kubernetes-path.md). The path is documented, not built. A chart is
not required for the Phase 8 gate.
