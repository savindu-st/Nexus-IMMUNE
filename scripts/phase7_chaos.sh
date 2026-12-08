#!/usr/bin/env bash
# Phase 7 Docker-only chaos drills. Never claims a pass when Docker is unavailable.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${ROOT}/artifacts/reports/phase7"
mkdir -p "${OUT}"
RESULT="${OUT}/chaos.json"

if ! command -v docker >/dev/null 2>&1 || ! docker info >/dev/null 2>&1; then
  cat >"${RESULT}" <<'JSON'
{"status":"not_run","reason":"docker_unavailable","drills":{"database_restart":"not_run","notification_loss":"not_run","wms_ack_loss":"not_run"}}
JSON
  echo "phase7 chaos: Docker unavailable; recorded not_run at ${RESULT}"
  exit 0
fi

cd "${ROOT}"
docker compose up -d --build --wait
docker compose restart postgres
for _ in $(seq 1 60); do
  if docker compose exec -T postgres pg_isready -U immune >/dev/null 2>&1; then
    break
  fi
  sleep 1
done
docker compose exec -T postgres pg_isready -U immune >/dev/null
cat >"${RESULT}" <<'JSON'
{"status":"partial","reason":"database_restart_executed","drills":{"database_restart":"pass","notification_loss":"not_run","wms_ack_loss":"not_run"}}
JSON
echo "phase7 chaos: database restart drill passed; notification-loss and WMS-ack-loss remain not_run"
