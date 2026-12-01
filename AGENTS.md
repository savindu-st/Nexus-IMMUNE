# IMMUNE — Agent Rules

These rules apply to every coding agent working in this repository. Read them before
changing code. `docs/architecture.md` is normative for behaviour, `contracts/` is normative
for syntax, and `docs/phases/phase-0-foundation.md` records the Phase 0 gate.

## Mandatory workflow

1. Read `progress.md` before starting work. It is the current project state, not a
   decorative changelog.
2. Make the requested change with tests and documentation.
3. Run the relevant checks (see Verification below). Do not claim a check passed unless it
   was run.
4. **Update `progress.md` in the same turn as any codebase change.** This is not optional.
   Add a dated entry under `Change log`, update `Last updated`, and update `Current status`
   or `Next` when the change affects either.
5. Report the change and the verification evidence to the user.

A codebase change includes source, tests, contracts, migrations, scripts, configuration,
CI, Docker/Compose, and project documentation. A pure question or read-only exploration
does not require an entry.

## Git rules

- **Never commit unless the user explicitly asks you to commit.** Do not amend, squash,
  tag, push, force-push, open a pull request, or change git history unless explicitly
  asked. A previous request to commit does not authorise future commits.
- Do not stage files or create commits as a side effect of "cleaning up".
- If the user asks to commit: update `progress.md` first, include it in the commit, and use
  a focused message describing the change.
- Keep the working tree changes visible and reversible; do not discard user work.

## `progress.md` rules

`progress.md` is a living document maintained by agents.

- Add newest change-log entries at the top, dated `YYYY-MM-DD`.
- Record what changed, the files/areas touched, the checks run, and any follow-up.
- Keep it factual and concise. Do not include secrets, tokens, passwords, PII, raw payloads
  or customer data.
- Do not rewrite or delete historical entries; correct them with a new entry if needed.
- If a change is incomplete, say so explicitly and list the remaining steps.
- If a check could not be run (for example Docker is unavailable), state that instead of
  implying it passed.

## Verification

Use the smallest relevant suite during development, then the full gate for phase-level work:

```bash
make lint              # Ruff check + format check
make typecheck         # mypy
make test-imports      # import-linter dependency rule
make test              # unit, property, contract, golden, API
make security          # privacy tests + secret scan + dependency audit
make migrate-check     # migrations from an empty database
make test-db-invariants
make compose-smoke     # requires Docker
make verify-phase0     # full Phase 0 gate
```

Database tests need `IMMUNE_TEST_DATABASE_URL` pointing at a migrated PostgreSQL database;
`make db-local-up` starts a throwaway local cluster. Compose needs a running Docker daemon.

## Code and safety rules

- Respect the dependency rule (`AGENTS.md` cannot override it): `domain` imports nothing
  inside IMMUNE; `application` orchestrates `domain`/`policy`; adapters implement ports;
  UI calls the API only.
- Never weaken or delete safety, determinism, privacy or audit tests to make a change pass.
- Never add operator, employee, user or device identifiers, free text, notes or worker-level
  metrics to events. Business references that can identify people are per-run HMACs.
- Control events require a bound, single-use approval. The public gateway rejects them;
  only the control writer path may write them.
- Keep the database as the final enforcement point for approval binding, immutability,
  audit append-only and `sim_truth` isolation.
- Do not put secrets in code, tests, fixtures, images, logs or Compose files.
- Hash scope and canonicalization follow ADR-0004 and `docs/determinism.md`; no floats in
  hashed domain records.
- Update the event contract, committed schemas and fixtures together (`make schemas`), and
  update `docs/event-contract.md`. Freeze rules apply from Phase 2.
- New migrations go in `migrations/<module>/versions/`; add grants and invariant tests.
- Keep changes consistent with the surrounding style and the existing Makefile/CI targets.

## Stop and ask

Ask before making a decision that changes a phase gate, a published contract, a safety
invariant, a trust boundary or a database role grant, unless the user already decided it.
When in doubt, record the question in `progress.md` under `Blocked` rather than guessing.
