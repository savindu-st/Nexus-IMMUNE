# Pilot Security

## Identity

- **OIDC only.** `IMMUNE_AUTH_MODE=oidc`; demo headers are refused. Verify RS256/ES256 with an
  allowlist and check `iss`, `aud`, `exp`, `nbf`, `iat` and a configurable clock skew.
- JWKS: URL (cached by `kid`, throttled refresh on an unknown key) or a mounted file for
  offline/pilot use. Reject `none`, HS256, unknown keys, wrong issuer/audience and expired
  tokens.
- **RBAC.** `configs/policy/auth.v1.yaml` maps claim values to the six operator roles plus the
  `ingest` service role. Unknown claims deny. The role matrix, requester ≠ approver, admin
  cannot approve stock writes and the L3/L4 rules remain in policy and the database.
- **Approver identity.** OIDC `sub` is the approver reference and is stored only in
  `audit.approval_identity`. No email, name, group or token is stored in events, cases,
  evidence, metrics or logs. The console shows role and reference only.

## Transport

- TLS terminates at the pinned Caddy proxy in `compose.pilot.yaml`. HSTS, CSP,
  `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy` and a
  2 MB request body limit are set.
- The application binds localhost; the proxy is the only published port.
- The demo remains HTTP on localhost and is not a pilot deployment.

## Secrets

- `SecretProvider` has environment and mounted-file adapters. `IMMUNE_<NAME>_FILE` is supported.
- Pilot startup requires database, maintenance, audit, OIDC, WMS and secret backend
  configuration; a missing required secret raises `MissingSecretError` and refuses startup.
- Never put a token, password or key in a report, fixture, image, Compose file or log. The
  secret scan and privacy tests run in CI.

## Audit

- The audit chain is append-only. `audit.anchor` is append-only: `immune_audit` can insert and
  read, `immune_app`/`readonly`/`eval` can read, and UPDATE/DELETE raise `ANCHOR_IMMUTABLE`.
- `immune-maintenance audit-anchor --sink file|stdout|webhook` writes a JSON line. A webhook
  uses a bounded timeout and no secret in the URL.
- `audit-anchor-verify` recomputes the head. A mismatch is `AUDIT_ANCHOR_MISMATCH`, an incident
  and an `audit_anchor` drill row; it never updates an anchor.
- The anchor file is local evidence. A pilot should use an external sink or managed immutable
  store.

## Console boundary

- Read-only for stock-changing decisions; no decision form.
- Demo scenario mutations are proxied server-side with a CSRF token and the demo admin header;
  the browser never holds a token or approver identity.
- The demo control router is absent in pilot mode and returns 404, not 403.
- In pilot mode the console reads its API bearer from `IMMUNE_QUERY_TOKEN_FILE`; the browser
  never receives the token.
- React escapes dynamic text; the bundle and fonts are self-hosted. No external fonts, CDNs or remote assets are required. The BFF sets a strict CSP with no inline script or style.

## Checklist

- [ ] OIDC negative matrix passes: missing, expired, wrong issuer, wrong audience, wrong
      algorithm, unknown key, unknown role, demo header refused.
- [ ] RBAC and separation of duties hold for every role.
- [ ] TLS probe passes; HSTS/CSP/security headers present; app not publicly exposed.
- [ ] Required secrets fail closed when missing; secret scan clean.
- [ ] Audit chain verifies; anchor ledger append-only; mismatch incident detected.
- [ ] `immune_audit_anchor_ok`, `immune_audit_chain_ok` and approval/WMS alerts loaded.
- [ ] Real-WMS assisted writes remain NO-GO (ADR-0037).
