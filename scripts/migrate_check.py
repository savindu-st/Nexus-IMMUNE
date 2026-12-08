#!/usr/bin/env python3
"""Create an empty scratch database, apply every module migration and verify the head.

This proves DB-01 without depending on the state of an existing development database. The
base URL comes from ``IMMUNE_DATABASE_URL`` (preferred) or ``DATABASE_URL``; the scratch
database is named ``<database>_migrate_check`` and is dropped afterwards.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

import psycopg

ROOT = Path(__file__).resolve().parents[1]


def _url() -> str:
    url = os.getenv("IMMUNE_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not url:
        print(
            "IMMUNE_DATABASE_URL is required (for example "
            "postgresql://postgres@127.0.0.1:55432/immune_test).",
            file=sys.stderr,
        )
        raise SystemExit(2)
    return url


def _admin_url(url: str, database: str) -> str:
    parsed = urlparse(url.replace("postgresql+psycopg://", "postgresql://", 1))
    return parsed._replace(path=f"/{database}").geturl()


def _scratch_url(url: str, database: str) -> str:
    return _admin_url(url, database)


def main() -> int:
    url = _url()
    parsed = urlparse(url.replace("postgresql+psycopg://", "postgresql://", 1))
    database = (parsed.path or "/immune").lstrip("/") or "immune"
    scratch = f"{database}_migrate_check"[:63]
    admin_url = _admin_url(url, "postgres")
    try:
        with psycopg.connect(admin_url, autocommit=True) as connection:
            connection.execute(f'DROP DATABASE IF EXISTS "{scratch}" WITH (FORCE)')
            connection.execute(f'CREATE DATABASE "{scratch}"')
    except psycopg.Error as exc:
        print(f"cannot create scratch database: {exc}", file=sys.stderr)
        return 1

    env = dict(os.environ)
    env["IMMUNE_DATABASE_URL"] = _scratch_url(url, scratch)
    try:
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=ROOT,
            env=env,
            check=True,
        )
        subprocess.run(
            [sys.executable, "-m", "alembic", "current"],
            cwd=ROOT,
            env=env,
            check=True,
        )
        with psycopg.connect(env["IMMUNE_DATABASE_URL"], autocommit=True) as connection:
            rows = connection.execute("SELECT version_num FROM alembic_version").fetchall()
        if not rows:
            print("alembic_version is empty", file=sys.stderr)
            return 1
        with psycopg.connect(env["IMMUNE_DATABASE_URL"], autocommit=True) as connection:
            required = [
                "ingestion.event_log",
                "triage.approval",
                "triage.approval_use",
                "triage.evidence_card",
                "triage.shadow_action",
                "audit.audit_log",
                "ops.retention_policy",
                "ops.dead_letter",
                "ops.recovery_drill",
                "ops.run_metrics",
                "twin.aggregate_state",
                "twin.run_state",
                "twin.stock_balance",
                "twin.obligation",
                "twin.feature_window",
                "twin.correction",
                "twin.source_health",
                "twin.baseline_profile",
                "twin.detector_artifact",
                "twin.detector_registry",
                "twin.detector_promotion",
                "twin.calibration",
                "triage.alarm",
                "triage.plan",
                "triage.plan_item",
                "triage.case_link",
                "triage.case_outcome",
                "triage.action_task",
                "triage.case_decision",
                "triage.event_sequence",
                "triage.suppression",
                "triage.reconciliation",
                "learning.fitness",
                "learning.credit",
                "learning.signature_memory",
                "learning.calibration_stats",
                "learning.audit_sample",
                "learning.audit_label",
                "learning.checkpoint",
                "learning.candidate",
                "learning.family_state",
                "learning.retirement",
                "sim_truth.run",
                "sim_truth.physical_balance",
                "sim_truth.physical_balance_event",
                "sim_truth.injection",
                "sim_truth.episode",
                "sim_truth.dataset_manifest",
            ]
            for relation in required:
                if connection.execute("SELECT to_regclass(%s)", (relation,)).fetchone()[0] is None:
                    print(f"missing relation after migration: {relation}", file=sys.stderr)
                    return 1
        print(f"migrations applied cleanly; head={rows[0][0]}")
        return 0
    except subprocess.CalledProcessError as exc:
        return exc.returncode or 1
    finally:
        try:
            with psycopg.connect(admin_url, autocommit=True) as connection:
                connection.execute(f'DROP DATABASE IF EXISTS "{scratch}" WITH (FORCE)')
        except psycopg.Error as exc:
            print(f"warning: could not drop scratch database: {exc}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
