# IMMUNE Pilot Package

This package is the operational handoff for a single-instance pilot. It uses the **same
images** as the demo. The pilot is a deployment profile, not a new build.

## Contents

| Document | Purpose |
|---|---|
| [deployment.md](deployment.md) | Managed PostgreSQL, services, TLS, secrets, rollout and rollback |
| [security.md](security.md) | OIDC, RBAC, TLS, secrets, audit anchoring and the security checklist |
| [backup-restore.md](backup-restore.md) | Local drill, managed PITR, RPO/RTO and verification |
| [assisted-mode.md](assisted-mode.md) | WMS contract, shadow period, GO/NO-GO and reconciliation |
| [kubernetes-path.md](kubernetes-path.md) | Documented Kubernetes/Helm path (no chart required) |

## What is in scope

- The operator console and Query API v1.
- The turnkey demo: seeded 7-day slices, deterministic player, offline Compose.
- Real-WMS HTTP read/write adapters verified against a deterministic fake WMS.
- OIDC bearer authentication, RBAC claim mapping, TLS termination, file/env secrets and audit
  head anchoring.
- Retention scheduling, archive-before-delete, backup/restore, PITR guidance, DLQ replay,
  projection rebuild and maintenance-window swap.
- Prometheus rules and a Grafana dashboard in the `pilot`/`ops` profiles.
- The runbook, threat model, five-minute video script, known limitations and ADRs.

## What is not in scope

- New detector families, retraining, V-detector/clonal evolution, reopening a holdout.
- A breaking Query API change or any event-contract change.
- Multi-warehouse, broker, cluster, autoscaling or multi-tenant routing.
- Real-WMS assisted writes without a real-site shadow period and a superseding ADR.
- A full physical/observed lot-expiry ledger (ADR-0037 defers it).

## Published limitations

The Phase 7 precision failure (**0.665049**), count-efficiency failure (**−33.86%**),
profile-B shift finding (**11.6755 points**), learning exploratory result, performance finding
(**4,378.983 s**) and chaos partial status are carried unchanged. See
[`../known-limitations.md`](../known-limitations.md) and
[`../phases/phase-7-report.md`](../phases/phase-7-report.md).

## Readiness checklist

- [ ] Managed PostgreSQL reachable; migrations at `0019 (head)`.
- [ ] OIDC issuer, audience, JWKS and role claim configured; negative matrix passes.
- [ ] TLS certificate and key mounted; proxy is the only published port.
- [ ] Required secrets present as files/env; missing secret fails closed.
- [ ] `IMMUNE_CONTROL_MODE=shadow` until ADR-0037 is superseded.
- [ ] Backup schedule, restore drill and PITR retention confirmed.
- [ ] Retention dry-run reviewed; `--apply` uses the maintenance credential.
- [ ] Audit anchor sink configured; `audit-anchor-verify` passes.
- [ ] Dashboards and alerts loaded; every alert metric exists.
- [ ] Runbook drills pass or are explicitly `not_run`.
- [ ] `make verify-phase8` evidence attached to the pilot record.

## Rollback

Stop the pilot profile, restore the previous application image and configuration, restore the
database from the last verified backup/PITR point if a migration or data change requires it,
and verify the audit head and anchor. The demo profile remains available as the local
reference. No pilot rollout is a new build phase; it is an operational activity.
