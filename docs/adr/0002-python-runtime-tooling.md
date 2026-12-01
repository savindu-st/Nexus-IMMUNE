# ADR-0002 — Python runtime and quality tooling

- **Status:** Accepted
- **Date:** 2026-12-01
- **References:** implementation plan §10; architecture §3.6

## Context

The system is a modular monolith with synchronous database access at low event rates.
The team needs one pinned interpreter, one lock file, fast linting/formatting and a type
checker that understands Pydantic.

## Decision

- **Runtime:** CPython 3.12, pinned in `.python-version` and `requires-python`.
- **Dependencies:** `uv` with a committed `uv.lock`; CI uses `uv sync --frozen`.
- **Lint/format:** Ruff, line length 100, `py312` target.
- **Types:** **mypy** (not pyright). Pydantic plugin enabled. `immune.domain`,
  `immune.application`, `immune.policy` and `immune.eval` are typed with
  `disallow_untyped_defs`; adapter boundaries are allowed untyped internals but public
  functions are annotated.
- **Tests:** pytest + Hypothesis; markers separate unit, property, contract, golden, db,
  api, security and compose suites.
- **Dependency audit:** `pip-audit` in CI; a local secret scanner runs in CI and
  pre-commit.
- **Formatting:** Ruff formatter, double quotes.

## Consequences

- One command (`make setup`) recreates the environment.
- Type checking cannot be skipped by choosing the other checker; ADR-0002 is the tie-break.
- New dependencies require a lock update and an audit pass.
- Tests are partitioned so CI can fail fast and publish focused artifacts.
