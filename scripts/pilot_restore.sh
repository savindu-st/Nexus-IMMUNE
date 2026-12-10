#!/usr/bin/env bash
# Phase 8 pilot restore drill: restore a custom-format dump into a fresh database, migrate,
# verify the event count, audit chain, anchor and rebuilt state hash, then record the drill.
# Managed PITR remains a documented procedure; this script is the local drill.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
BACKUP_DIR="${1:-}"
TARGET_URL="${IMMUNE_RESTORE_DATABASE_URL:-}"
RUN_ID="${IMMUNE_RUN_ID:-}"
EXPECTED_EVENTS="${IMMUNE_EXPECTED_EVENTS:-}"
EXPECTED_STATE="${IMMUNE_EXPECTED_STATE_HASH:-}"

fail() { echo "restore refused: $1" >&2; exit 2; }

[ -n "$BACKUP_DIR" ] || fail "usage: pilot_restore.sh <backup-dir>"
[ -f "$BACKUP_DIR/immune.dump" ] || fail "backup dump is missing"
[ -n "$TARGET_URL" ] || fail "IMMUNE_RESTORE_DATABASE_URL is required"
command -v pg_restore >/dev/null 2>&1 || { echo "restore not_run: pg_restore is not installed"; exit 0; }

SHA="$(sha256sum "$BACKUP_DIR/immune.dump" | awk '{print $1}')"
python3 - "$BACKUP_DIR" "$SHA" <<'PY'
import json, sys
from pathlib import Path
manifest = json.loads((Path(sys.argv[1]) / "backup.json").read_text(encoding="utf-8"))
actual = sys.argv[2]
if manifest.get("sha256") != actual:
    raise SystemExit("backup SHA-256 does not match the manifest")
print("backup SHA-256 verified")
PY

PG_TARGET="${TARGET_URL/postgresql+psycopg:/postgresql:}"
RESTORE_ERR="$(mktemp)"
trap 'rm -f "$RESTORE_ERR"' EXIT

# PostgreSQL does not support loading a dump made by a newer pg_dump into an older server.
# A newer client adds `SET transaction_timeout = 0;`, which a pre-17 server rejects. Ignore
# exactly that header error and fail on anything else; the verification below still has to
# pass against the restored database.
if ! pg_restore --dbname "$PG_TARGET" --clean --if-exists --no-owner --no-privileges \
  "$BACKUP_DIR/immune.dump" 2>"$RESTORE_ERR"; then
  errors="$(grep -c '^pg_restore: error:' "$RESTORE_ERR" || true)"
  timeouts="$(grep -c 'unrecognized configuration parameter "transaction_timeout"' "$RESTORE_ERR" || true)"
  if [ "$errors" -gt 0 ] && [ "$errors" -eq "$timeouts" ]; then
    echo "restore note: ignored $timeouts transaction_timeout header error(s) from a newer pg_dump" >&2
  else
    cat "$RESTORE_ERR" >&2
    echo "restore failed: pg_restore reported errors other than the transaction_timeout header" >&2
    exit 1
  fi
fi
IMMUNE_DATABASE_URL="$TARGET_URL" uv run alembic upgrade head

EXTRA=()
[ -n "$EXPECTED_EVENTS" ] && EXTRA+=(--expected-events "$EXPECTED_EVENTS")
[ -n "$EXPECTED_STATE" ] && EXTRA+=(--expected-state-hash "$EXPECTED_STATE")
uv run python scripts/pilot_verify.py \
  --database-url "$TARGET_URL" \
  --run-id "$RUN_ID" \
  --out "$BACKUP_DIR/restore_verification.json" \
  "${EXTRA[@]}"

if [ -n "${IMMUNE_MAINTENANCE_DATABASE_URL:-}" ] && [ -n "$RUN_ID" ]; then
  uv run immune-maintenance record-drill \
    --database-url "$TARGET_URL" \
    --run-id "$RUN_ID" \
    --drill-type backup_restore \
    --status pass \
    --reason backup_restore_verified \
    --metadata-json "{\"backup\": \"$BACKUP_DIR\", \"sha256\": \"$SHA\"}" >/dev/null
fi
echo "restore verification passed"
