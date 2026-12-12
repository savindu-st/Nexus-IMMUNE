#!/usr/bin/env bash
# Backup PostgreSQL from the running AWS Compose container and upload to S3 with SHA-256 manifest.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [ -f /opt/immune/aws-context.env ]; then
  set -a
  # shellcheck disable=SC1091
  source /opt/immune/aws-context.env
  set +a
fi

if [ -f "$ROOT/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/.env"
  set +a
fi

AWS_REGION="${AWS_REGION:-us-east-1}"
BACKUP_BUCKET="${IMMUNE_BACKUP_S3_BUCKET:-}"
BACKUP_ROOT="${IMMUNE_BACKUP_DIR:-/opt/immune/backups}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DEST="$BACKUP_ROOT/$STAMP"

if [ -z "$BACKUP_BUCKET" ]; then
  SSM_PREFIX="${IMMUNE_SSM_PREFIX:-/immune/prod}"
  BACKUP_BUCKET="$(aws ssm get-parameter --region "$AWS_REGION" --name "${SSM_PREFIX}/backup_s3_bucket" --query 'Parameter.Value' --output text 2>/dev/null || true)"
fi

mkdir -p "$DEST"

COMPOSE_ARGS=(--env-file "$ROOT/.env" -f "$ROOT/compose.yaml" -f "$ROOT/compose.aws.yaml")
DUMP_FILE="$DEST/immune.dump"

docker compose "${COMPOSE_ARGS[@]}" exec -T postgres \
  pg_dump -U "${POSTGRES_USER:-immune}" -d "${POSTGRES_DB:-immune}" --format=custom --no-owner --no-privileges \
  > "$DUMP_FILE"

SHA="$(sha256sum "$DUMP_FILE" | awk '{print $1}')"
python3 - "$DEST" "$DUMP_FILE" "$SHA" <<'PY'
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

dest = Path(sys.argv[1])
dump_file = Path(sys.argv[2])
sha = sys.argv[3]
manifest = {
    "status": "pass",
    "created_at": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
    "format": "pg_dump-custom",
    "file": dump_file.name,
    "size_bytes": dump_file.stat().st_size,
    "sha256": sha,
}
(dest / "backup.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(json.dumps(manifest, indent=2, sort_keys=True))
PY

if [ -n "$BACKUP_BUCKET" ]; then
  aws s3 cp "$DEST/" "s3://${BACKUP_BUCKET}/postgres/${STAMP}/" --recursive --region "$AWS_REGION"
  echo "Uploaded backup to s3://${BACKUP_BUCKET}/postgres/${STAMP}/"
fi

# Retain 7 days of local dumps on EBS; S3 keeps 35 days via bucket lifecycle policy.
find "$BACKUP_ROOT" -mindepth 1 -maxdepth 1 -type d -mtime +7 -exec rm -rf {} + || true
