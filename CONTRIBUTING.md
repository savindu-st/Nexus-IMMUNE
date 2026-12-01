# Contributing to IMMUNE

## Workflow

- Trunk-based development. Branch from `main`, keep branches short-lived, merge with a pull
  request and required CI checks.
- A feature is complete when it has tests, documentation and the relevant invariant check.
- Never weaken a safety, determinism or privacy test to make a change pass. Change the
  contract by ADR/version bump instead.
- Phase-gated delivery: do not start a later phase's work to avoid finishing the current
  gate.

## Required checks

`lint`, `typecheck` (including import-linter), `unit`, `property`, `contract`, `golden`,
`db`, `security` and `compose` must pass. Configure them as required status checks on
`main`. `make verify-phase0` runs the same set locally (Compose needs a running Docker
daemon).

## Local loop

```bash
make setup
make lint typecheck test-imports
make test                 # unit, property, contract, golden, api
make db-local-up          # throwaway PostgreSQL on 127.0.0.1:55432
export IMMUNE_DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:55432/immune_test
export IMMUNE_TEST_DATABASE_URL=$IMMUNE_DATABASE_URL
make migrate
make test-db-invariants
make db-local-down
```

`docker compose up --build --wait` runs the skeleton; `make compose-smoke` starts, probes
and tears it down.

## Code layout rules

- `domain` imports nothing inside IMMUNE. It never reads the wall clock, files,
  environment variables or the database.
- `application` orchestrates domain/policy and defines the seven ports.
- `adapters` implement ports. They may import domain/application/policy, never workers,
  UI or eval.
- `workers` may import adapters; they do not import UI/eval.
- The UI calls the API only.
- `eval` may import everything; it is a harness, not a deployed service.
- Enforced by `import-linter` (`make test-imports`).

## Contracts

- Event models in `src/immune/domain/events.py` are the executable source. Run `make
  schemas` after a change; commit the regenerated files and update
  `docs/event-contract.md` and fixtures.
- Unknown fields are rejected. Do not add a free-text or operator/device field.
- A schema change is additive within v1 until the Phase 2 freeze; after that, a version
  bump and upcaster are required.
- OpenAPI changes update `contracts/openapi/*.yaml`; examples are validation-tested.
- The UI never reads the database and approver identity is never exposed by Query.

## Database changes

- Add a module-scoped Alembic revision under `migrations/<module>/versions/`.
- Include forward SQL and a downgrade where practical; prefer expand/contract.
- Add the table to the grant matrix and the role tests in `tests/integration/db/test_grants.py`.
- Safety invariants belong in the database, not only in application code.
- Run `make migrate-check` (empty database) and `make test-db-invariants`.

## Hash and determinism changes

- Hash scope is documented in `docs/determinism.md` and ADR-0004.
- No floats in hashed records; Decimal for quantities, integer cents for money.
- Add or update golden fixtures and mutation tests. A changed golden hash needs a reviewed
  commit explaining the canonical change.

## Security and privacy

- No secrets in code, tests, images, logs or fixtures. Use `.env` locally; the pilot uses
  an external secret manager.
- No operator/employee/user/device identifiers; no free text; no worker-level metrics.
- Pseudonymous business references use per-run HMACs.
- Run `make security` before opening a pull request.

## Agent workflow

Coding agents must follow [`AGENTS.md`](AGENTS.md). In particular:

- Keep [`progress.md`](progress.md) current in the same change as any codebase update.
- Do not commit, amend, push, tag or open a pull request unless explicitly asked.

Humans should keep the same progress log discipline so the phase state is reviewable
without reconstructing it from commit history.

## Pull requests

- Explain the invariant or contract affected and the evidence (commands/output).
- Link the ADR when a decision changes.
- Keep the diff focused; do not reformat unrelated files.
- The Phase 0 report (`docs/phases/phase-0-report.md`) records gate evidence; update it when
  a deliverable's evidence changes.
