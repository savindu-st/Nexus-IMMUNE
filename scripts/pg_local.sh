#!/usr/bin/env bash
# Throwaway PostgreSQL for local Phase 0 checks. Demo-only: trust auth on 127.0.0.1.
set -euo pipefail

PGDATA="${IMMUNE_PGDATA:-/tmp/opencode/immune-pg}"
PGPORT="${IMMUNE_PGPORT:-55432}"
PGHOST="${IMMUNE_PGHOST:-127.0.0.1}"
LOG="${PGDATA}.log"
DB="${IMMUNE_TEST_DB:-immune_test}"

start() {
  mkdir -p "$(dirname "$PGDATA")"
  if [[ ! -f "$PGDATA/PG_VERSION" ]]; then
    initdb -D "$PGDATA" -U postgres --auth=trust --no-instructions >/dev/null
  fi
  if ! pg_ctl -D "$PGDATA" status >/dev/null 2>&1; then
    if pg_isready -h "$PGHOST" -p "$PGPORT" >/dev/null 2>&1; then
      echo "Port $PGPORT already has a PostgreSQL server." >&2
      echo "Use that server (set IMMUNE_DATABASE_URL) or set IMMUNE_PGPORT to a free port." >&2
      exit 1
    fi
    if ! pg_ctl -D "$PGDATA" \
      -o "-p $PGPORT -k $(dirname "$PGDATA") -c listen_addresses=$PGHOST -c logging_collector=off" \
      -l "$LOG" start >/dev/null; then
      echo "PostgreSQL failed to start. Log: $LOG" >&2
      tail -n 40 "$LOG" >&2 || true
      exit 1
    fi
  fi
  ready=0
  for _ in $(seq 1 30); do
    if pg_isready -h "$PGHOST" -p "$PGPORT" -U postgres >/dev/null 2>&1; then
      ready=1
      break
    fi
    sleep 0.5
  done
  if [[ "$ready" -ne 1 ]]; then
    echo "PostgreSQL did not become ready. Log: $LOG" >&2
    tail -n 40 "$LOG" >&2 || true
    exit 1
  fi
  if ! psql -h "$PGHOST" -p "$PGPORT" -U postgres -tAc \
    "SELECT 1 FROM pg_database WHERE datname='$DB'" | grep -q 1; then
    createdb -h "$PGHOST" -p "$PGPORT" -U postgres "$DB"
  fi
  echo "PostgreSQL ready at postgresql://postgres@$PGHOST:$PGPORT/$DB"
  echo "export IMMUNE_DATABASE_URL=postgresql+psycopg://postgres@$PGHOST:$PGPORT/$DB"
  echo "export IMMUNE_TEST_DATABASE_URL=postgresql+psycopg://postgres@$PGHOST:$PGPORT/$DB"
}

stop() {
  if pg_ctl -D "$PGDATA" status >/dev/null 2>&1; then
    pg_ctl -D "$PGDATA" stop -m fast >/dev/null
    echo "PostgreSQL stopped"
  else
    echo "PostgreSQL is not running"
  fi
}

status() {
  pg_ctl -D "$PGDATA" status || true
}

case "${1:-}" in
  start) start ;;
  stop) stop ;;
  status) status ;;
  *) echo "usage: $0 {start|stop|status}" >&2; exit 2 ;;
esac
