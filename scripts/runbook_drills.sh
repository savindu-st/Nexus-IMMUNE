#!/usr/bin/env bash
# Run the Phase 8 local runbook drills and write the JSON report.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
uv run python scripts/phase8_runbook_drills.py "$@"
