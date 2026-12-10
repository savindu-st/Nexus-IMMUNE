#!/usr/bin/env bash
# Generate a local self-signed TLS certificate for the pilot proxy. Never commit the output.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEST="${1:-$ROOT/secrets/tls}"
HOST="${IMMUNE_PILOT_HOST:-localhost}"

if ! command -v openssl >/dev/null 2>&1; then
  echo "openssl is not installed; cannot create the local pilot certificate" >&2
  exit 2
fi
mkdir -p "$DEST"
chmod 700 "$DEST"
openssl req -x509 -newkey rsa:2048 -sha256 -days 30 -nodes \
  -keyout "$DEST/pilot.key" -out "$DEST/pilot.crt" \
  -subj "/CN=$HOST" -addext "subjectAltName=DNS:$HOST,IP:127.0.0.1" >/dev/null 2>&1
chmod 600 "$DEST/pilot.key"
echo "wrote $DEST/pilot.crt and $DEST/pilot.key (local only; never commit)"
