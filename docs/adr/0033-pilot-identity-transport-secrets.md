# ADR-0033 — Pilot identity, transport and secrets (Phase 8)

- **Status:** Accepted
- **Date:** 2026-12-09
- **Scope:** Phase 8 OIDC, RBAC, TLS, secret providers, audit anchoring
- **References:** architecture §11; ADR-0009; `configs/policy/auth.v1.yaml`;
  `docs/pilot/security.md`

## Context

The demo authenticates with an explicit `X-Immune-Demo-Role` header and binds localhost only.
The pilot needs authenticated identities, separation of duties, encrypted transport, secret
injection and an externalizable audit anchor. A vendor-specific identity provider is not
required.

## Decision

1. **Generic OIDC.** Verify signed RS256/ES256 bearer tokens with an algorithm allowlist and
   `iss`, `aud`, `exp`, `nbf`, `iat` checks and a configurable clock skew. JWKS comes from a
   URL or a local file; the URL path caches by `kid` and refreshes on an unknown key with a
   bounded throttle. Reject `none`, HS256, unknown keys, wrong issuer/audience and expired
   tokens. The demo header is refused in OIDC mode.
2. **RBAC.** `configs/policy/auth.v1.yaml` maps claim values to the existing roles. Unknown
   claims deny. The role matrix, separation of duties, L3/L4 compatibility and the database
   trigger remain in policy and the database. OIDC `sub` is the approver reference; no email,
   name or group is stored in events, cases or evidence.
3. **TLS.** The pilot overlay terminates TLS at a pinned Caddy proxy, sets HSTS, CSP,
   `X-Content-Type-Options`, `Referrer-Policy` and a request body limit, and proxies only the
   API and UI. The application binds localhost; the proxy is the only published port. The
   demo stays HTTP on localhost.
4. **Secrets.** A `SecretProvider` protocol has environment and mounted-file adapters.
   `IMMUNE_<NAME>_FILE` is supported for Docker/Kubernetes mounts. Missing required pilot
   secrets fail closed at startup. Secret values are never logged, returned in problem details
   or written to reports.
5. **Audit anchoring.** An append-only `audit.anchor` ledger records `run_id`, `anchor_seq`,
   `head_hash`, `prev_anchor_hash`, `anchored_at`, `sink` and an opaque `external_ref`.
   `immune-maintenance audit-anchor` writes a JSON line to a file, stdout or a bounded-timeout
   webhook. Verification recomputes the head and reports `AUDIT_ANCHOR_MISMATCH` as an
   incident; it never updates an anchor.

## Consequences

- The pilot profile cannot start without OIDC, TLS, database, maintenance, audit and WMS
  configuration. The demo profile remains explicit and localhost-only.
- The only personal-data exception stays the approver identity in `audit.approval_identity`.
- No new database role is introduced; the new anchor and projection tables follow the existing
  least-privilege grants.
