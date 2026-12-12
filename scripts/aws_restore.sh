#!/usr/bin/env bash
# Restore a PostgreSQL custom-format backup from S3 (or local dir) into the AWS Compose postgres container.
# Usage: bash scripts/aws_restore.sh <s3://bucket/postgres/TIMESTAMP/ | /opt/immune/backups/TIMESTAMP>
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

SOURCE="${1:-}"
if [ -z "$SOURCE" ]; then
  echo "Usage: $0 <s3://bucket/postgres/TIMESTAMP/ | local-backup-dir>" >&2
  exit 2
fi

if [ -f "$ROOT/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/.env"
  set +a
fi

AWS_REGION="${AWS_REGION:-us-east-1}"
TMP_DIR=""
trap 'if [ -n "$TMP_DIR" ] && [ -d "$TMP_DIR" ]; then rm -rf "$TMP_DIR"; fi' EXIT

if [[ "$SOURCE" == s3://* ]]; then
  TMP_DIR="$(mktemp -d)"
  aws s3 cp "$SOURCE" "$TMP_DIR/" --recursive --region "$AWS_REGION"
  BACKUP_DIR="$TMP_DIR"
else
  BACKUP_DIR="$SOURCE"
fi

[ -f "$BACKUP_DIR/immune.dump" ] || { echo "Missing immune.dump in $BACKUP_DIR" >&2; exit 2; }
[ -f "$BACKUP_DIR/backup.json" ] || { echo "Missing backup.json in $BACKUP_DIR" >&2; exit 2; }

SHA="$(sha256sum "$BACKUP_DIR/immune.dump" | awk '{print $1}')"
python3 - "$BACKUP_DIR" "$SHA" <<'PY'
import json
import sys
from pathlib import Path

manifest = json.loads((Path(sys.argv[1]) / "backup.json").read_text(encoding="utf-8"))
if manifest.get("sha256") != sys.argv[2]:
    raise SystemExit("SHA-256 verification failed")
print("Backup SHA-256 verified")
PY

COMPOSE_ARGS=(--env-file "$ROOT/.env" -f "$ROOT/compose.yaml" -f "$ROOT/compose.aws.yaml")

echo "==> Stopping application writers before restore"
docker compose "${COMPOSE_ARGS[@]}" stop api worker control-writer simulator maintenance ui || true

echo "==> Restoring database inside postgres container"
docker compose "${COMPOSE_ARGS[@]}" exec -T postgres \
  pg_restore -U "${POSTGRES_USER:-immune}" -d "${POSTGRES_DB:-immune}" --clean --if-exists --no-owner --no-privileges \
  < "$BACKUP_DIR/immune.dump"

echo "==> Running migrations to ensure schema is at head"
docker compose "${COMPOSE_ARGS[@]}" run --rm --no-deps migrate

echo "==> Restarting services"
docker compose "${COMPOSE_ARGS[@]}" --profile ops up -d --no-build --wait --wait-timeout 240
echo "Restore complete"
