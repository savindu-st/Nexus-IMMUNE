#!/usr/bin/env bash
# Deploy or roll back IMMUNE on the EC2 host using AWS SSM Parameter Store + ECR.
# Usage: IMMUNE_IMAGE=<ecr-uri>:<tag> bash scripts/aws_deploy.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [ -f /opt/immune/aws-context.env ]; then
  set -a
  # shellcheck disable=SC1091
  source /opt/immune/aws-context.env
  set +a
fi

AWS_REGION="${AWS_REGION:-us-east-1}"
SSM_PREFIX="${IMMUNE_SSM_PREFIX:-/immune/prod}"
IMAGE_URI="${1:-${IMMUNE_IMAGE:-}}"

if [ -z "$IMAGE_URI" ]; then
  echo "IMMUNE_IMAGE (or positional image URI argument) is required" >&2
  exit 2
fi

echo "==> Fetching configuration from AWS SSM Parameter Store (${SSM_PREFIX})"
PARAMS_JSON="$(aws ssm get-parameters-by-path \
  --region "$AWS_REGION" \
  --path "$SSM_PREFIX" \
  --with-decryption \
  --recursive \
  --output json)"

get_param() {
  local key="$1"
  local fallback="${2:-}"
  local val
  val="$(printf '%s' "$PARAMS_JSON" | jq -r --arg name "${SSM_PREFIX}/${key}" '.Parameters[] | select(.Name == $name) | .Value' | head -n1)"
  if [ -z "$val" ] || [ "$val" = "null" ]; then
    printf '%s' "$fallback"
  else
    printf '%s' "$val"
  fi
}

PG_PW="$(get_param postgres_password)"
CSRF_SEC="$(get_param ui_csrf_secret)"
EDGE_PW="$(get_param edge_password)"
EDGE_USER="$(get_param edge_user operator)"
EDGE_PROTECT="$(get_param edge_protect true)"
GRAFANA_PW="$(get_param grafana_admin_password)"
BACKUP_BUCKET="$(get_param backup_s3_bucket)"
SITE_ADDR="$(get_param site_address :80)"
APP_ENV="$(get_param immune_env demo)"
AUTH_MODE="$(get_param immune_auth_mode demo)"
ENABLE_OBS="$(get_param enable_observability false)"

if [ -z "$PG_PW" ] || [ -z "$CSRF_SEC" ]; then
  echo "Missing required SSM parameters under ${SSM_PREFIX}" >&2
  exit 2
fi

ENV_FILE="$ROOT/.env"
umask 077
cat <<EOF >"$ENV_FILE"
IMMUNE_IMAGE=${IMAGE_URI}
IMMUNE_ENV=${APP_ENV}
IMMUNE_AUTH_MODE=${AUTH_MODE}
IMMUNE_LOG_LEVEL=INFO
IMMUNE_RUN_ID=demo-7day-a
IMMUNE_LIVE_RUNS=demo-7day-a,demo-7day-b,demo-7day-chaos,demo-legitimate
IMMUNE_CONTROL_MODE=shadow
IMMUNE_RETENTION_DAYS=90
IMMUNE_RETENTION_APPLY=0
IMMUNE_MAINTENANCE_INTERVAL_SECONDS=900
IMMUNE_SITE_ADDRESS=${SITE_ADDR}
POSTGRES_USER=immune
POSTGRES_DB=immune
POSTGRES_PASSWORD=${PG_PW}
IMMUNE_UI_CSRF_SECRET=${CSRF_SEC}
GRAFANA_ADMIN_PASSWORD=${GRAFANA_PW}
IMMUNE_BACKUP_S3_BUCKET=${BACKUP_BUCKET}
AWS_REGION=${AWS_REGION}
EOF
chmod 600 "$ENV_FILE"

echo "==> Configuring Caddy edge security snippet"
mkdir -p "$ROOT/ops/aws/conf.d"
AUTH_CADDY="$ROOT/ops/aws/conf.d/10-auth.caddy"
: >"$AUTH_CADDY"
chmod 600 "$AUTH_CADDY"

if [ "$AUTH_MODE" = "demo" ]; then
  cat <<'EOF' >>"$AUTH_CADDY"
@blocked_demo_api path /v1/* /metrics
handle @blocked_demo_api {
	respond "Direct API access is disabled in public demo mode; use the console or SSH/SSM tunnel." 403
}
EOF
fi

if [ "$EDGE_PROTECT" = "true" ] && [ -n "$EDGE_PW" ]; then
  EDGE_HASH="$(docker run --rm -e EDGE_PW="$EDGE_PW" caddy:2.8.4-alpine sh -c 'caddy hash-password --plaintext "$EDGE_PW"')"
  cat <<EOF >>"$AUTH_CADDY"
basic_auth @protected {
	${EDGE_USER} ${EDGE_HASH}
}
EOF
fi

ECR_REGISTRY="${IMAGE_URI%%/*}"
echo "==> Logging into ECR registry ${ECR_REGISTRY}"
aws ecr get-login-password --region "$AWS_REGION" | docker login --username AWS --password-stdin "$ECR_REGISTRY"

COMPOSE_ARGS=(--env-file "$ENV_FILE" -f "$ROOT/compose.yaml" -f "$ROOT/compose.aws.yaml")

echo "==> Pulling container image ${IMAGE_URI}"
docker compose "${COMPOSE_ARGS[@]}" pull api worker control-writer ui maintenance migrate seed simulator

if [ -n "$BACKUP_BUCKET" ] && docker compose "${COMPOSE_ARGS[@]}" ps --status running postgres 2>/dev/null | grep -q postgres; then
  echo "==> Taking pre-deploy PostgreSQL backup to S3"
  bash "$ROOT/scripts/aws_backup.sh" || echo "Pre-deploy backup skipped or failed; continuing only if DB is fresh"
fi

echo "==> Starting PostgreSQL and running Alembic migrations"
docker compose "${COMPOSE_ARGS[@]}" up -d --no-build --wait postgres
docker compose "${COMPOSE_ARGS[@]}" run --rm --no-deps migrate

PROFILES=(--profile ops)
if [ "$ENABLE_OBS" = "true" ]; then
  PROFILES+=(--profile observability)
fi

echo "==> Starting IMMUNE services (${PROFILES[*]})"
docker compose "${COMPOSE_ARGS[@]}" "${PROFILES[@]}" up -d --no-build --remove-orphans --wait --wait-timeout 240
docker compose "${COMPOSE_ARGS[@]}" "${PROFILES[@]}" ps

echo "==> Running post-deploy health probes"
python3 - <<'PY'
import json
import sys
import time
import urllib.error
import urllib.request

checks = {
    "http://127.0.0.1:8000/healthz": 200,
    "http://127.0.0.1:8000/readyz": 200,
    "http://127.0.0.1:8000/metrics": 200,
    "http://127.0.0.1:8501/healthz": 200,
}

deadline = time.time() + 120
last = {}
while True:
    pending = False
    for url, expected in checks.items():
        try:
            with urllib.request.urlopen(url, timeout=5) as resp:
                body = resp.read()
                last[url] = resp.status
                if resp.status != expected:
                    pending = True
                if url.endswith("/metrics") and b"immune_" not in body:
                    print("metrics payload missing immune_ counters", file=sys.stderr)
                    sys.exit(1)
                if url.endswith("/readyz"):
                    ready = json.loads(body)
                    if ready.get("storage") != "postgresql":
                        print(f"unexpected readyz payload: {ready}", file=sys.stderr)
                        sys.exit(1)
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            pending = True
            last[url] = str(exc)
    if not pending:
        break
    if time.time() > deadline:
        print(f"deploy health probes failed: {last}", file=sys.stderr)
        sys.exit(1)
    time.sleep(3)

print("AWS post-deploy probes passed:", json.dumps(last))
PY

echo "==> Pruning old Docker images (>72h) to preserve EBS disk space"
docker image prune -af --filter "until=72h" >/dev/null || true

echo "==> Deploy complete: ${IMAGE_URI}"
