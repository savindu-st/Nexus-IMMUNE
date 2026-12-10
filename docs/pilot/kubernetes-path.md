# Kubernetes/Helm Path (Documented, Not Built)

Phase 8 does not ship a chart. This path names the pieces a chart would encode so a pilot
deployment can be planned without inventing a second architecture.

## Workloads

| Workload | Kind | Replicas | Notes |
|---|---|---|---|
| api | Deployment | 1–2 | `/healthz`, `/readyz`; service port 8000; no public ingress |
| worker | Deployment | 1 | live pipeline; readiness on heartbeat |
| control-writer | Deployment | 1 | singleton; WMS credentials |
| ui | Deployment | 1 | service port 8501 |
| maintenance | CronJob/Deployment | 1 | retention dry-run/apply, anchor, swap |
| migrate | Job | 1 | `alembic upgrade head` at `0019` |
| postgres | External | n/a | managed service; no in-cluster production database |

Do not run `seed` or `simulator` in a pilot namespace; they are demo workloads.

## Configuration

- ConfigMap: `IMMUNE_ENV=pilot`, `IMMUNE_AUTH_MODE=oidc`, OIDC issuer/audience/role claim,
  `IMMUNE_CONTROL_MODE=shadow`, retention/interval settings.
- Secret: `IMMUNE_DATABASE_URL`, `IMMUNE_MAINTENANCE_DATABASE_URL`,
  `IMMUNE_AUDIT_DATABASE_URL`, WMS token, TLS material (or cert-manager).
- `IMMUNE_<NAME>_FILE` mounts from a Secret volume at `/run/secrets`; the app supports it.
- A managed secret manager is the production path; no vendor client is implemented.

## Networking

- NetworkPolicy: API/UI accept traffic only from the ingress/proxy; PostgreSQL only from the
  application namespace; egress to WMS and OIDC only.
- Ingress/Service mesh terminates TLS; HSTS/CSP/security headers at the ingress (or keep the
  Caddy proxy as a sidecar/edge).
- The app binds localhost in the pilot profile; the ingress is the only public entry.

## Probes and lifecycle

- API: readiness `/readyz` (database), liveness `/healthz`.
- UI: `/healthz`.
- Workers: heartbeat file age; use an exec probe against `immune.workers.healthcheck`.
- `preStop`/termination grace for the control writer so an in-flight saga can finish.
- PodDisruptionBudget for the API; the control writer is a singleton by design.

## Storage and backup

- The archive volume is a PersistentVolume (or object store adapter, future work).
- PostgreSQL backups/PITR are managed-service features, not a chart concern.
- The audit anchor sink is an external immutable store or a mounted append-only volume.

## Rollout and rollback

- Image rollout is a normal Deployment update. Migrations are a separate Job and must be
  backwards compatible for the rollout window.
- Roll back by redeploying the previous image and, if a migration requires it, restoring from
  the verified backup/PITR point. Do not hand-edit `alembic_version`.
- The projection swap is a maintenance-window operation, not a rollout step.

## Why no chart in Phase 8

The phase gate requires the same images and a documented path, not a chart. A chart adds
maintenance and a new deployment surface; the owner may request one as a separate increment.
