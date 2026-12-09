#!/usr/bin/env bash
# Phase 8 pilot backup: pg_dump custom format, SHA-256 and a manifest.
# The database URL is never written to the manifest. If the PostgreSQL client is absent the
# script records a not_run drill and exits 0 so the runbook can report honestly.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
OUT_ROOT="${1:-artifacts/backups}"
DATABASE_URL="${IMMUNE_DATABASE_URL:-}"
RUN_ID="${IMMUNE_RUN_ID:-}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DEST="$OUT_ROOT/$STAMP"
mkdir -p "$DEST"

record_not_run() {
  local reason="$1"
  python3 - "$DEST" "$reason" <<'PY'
import json, sys
from pathlib import Path
dest = Path(sys.argv[1]); reason = sys.argv[2]
(dest / "backup.json").write_text(json.dumps({
    "status": "not_run",
    "reason": reason,
    "created_at": __import__("datetime").datetime.now(__import__("datetime").UTC).isoformat(),
}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
PY
  echo "backup not_run: $reason"
  exit 0
}

if [ -z "$DATABASE_URL" ]; then
  record_not_run "IMMUNE_DATABASE_URL is not set"
fi
if ! command -v pg_dump >/dev/null 2>&1; then
  record_not_run "pg_dump is not installed"
fi

PG_URL="${DATABASE_URL/postgresql+psycopg:/postgresql:}"
FILE="$DEST/immune.dump"
pg_dump "$PG_URL" --format=custom --no-owner --no-privileges --file "$FILE"
SHA="$(sha256sum "$FILE" | awk '{print $1}')"
python3 - "$DEST" "$FILE" "$SHA" "$RUN_ID" <<'PY'
import json, sys
from datetime import UTC, datetime
from pathlib import Path
dest = Path(sys.argv[1]); file = Path(sys.argv[2]); sha = sys.argv[3]; run_id = sys.argv[4]
manifest = {
    "status": "pass",
    "created_at": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
    "format": "pg_dump-custom",
    "file": file.name,
    "sha256": sha,
    "run_id": run_id or None,
}
(dest / "backup.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(json.dumps(manifest, indent=2, sort_keys=True))
PY
