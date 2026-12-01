#!/usr/bin/env bash
# Start the Compose skeleton, probe health/readiness/metrics and the UI, then tear down.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if ! docker info >/dev/null 2>&1; then
  echo "docker daemon is not available; start Docker to run compose-smoke" >&2
  exit 1
fi

cleanup() {
  docker compose down -v --remove-orphans >/dev/null 2>&1 || true
}
trap cleanup EXIT

docker compose up -d --build --wait --wait-timeout 240
docker compose ps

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
for _ in range(40):
    pending = False
    for url, expected in checks.items():
        try:
            with urllib.request.urlopen(url, timeout=5) as response:
                status = response.status
                body = response.read()
                last[url] = status
                if status != expected:
                    pending = True
                if url.endswith("/metrics") and b"immune_" not in body:
                    print("metrics payload missing immune_ counters", file=sys.stderr)
                    sys.exit(1)
                if url.endswith("/readyz"):
                    json.loads(body)
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            pending = True
            last[url] = str(exc)
    if not pending:
        break
    if time.time() > deadline:
        print(f"health probes did not pass: {last}", file=sys.stderr)
        sys.exit(1)
    time.sleep(3)
else:
    print(f"health probes did not pass: {last}", file=sys.stderr)
    sys.exit(1)

print("compose smoke probes passed")
PY

echo "compose smoke passed"
