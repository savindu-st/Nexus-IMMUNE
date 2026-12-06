"""DuckDB query scaffold over Parquet datasets and match tables (Phase 3, HARN4)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb

from immune.eval.dataset import (
    EPISODES_FILE,
    EVENTS_FILE,
    INJECTIONS_FILE,
    PHYSICAL_BALANCE_FILE,
)


def connection(dataset_dir: Path, *, matches: Path | None = None) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    for name, path in (
        ("events", dataset_dir / EVENTS_FILE),
        ("episodes", dataset_dir / EPISODES_FILE),
        ("injections", dataset_dir / INJECTIONS_FILE),
        ("physical_balance", dataset_dir / PHYSICAL_BALANCE_FILE),
    ):
        escaped = str(path).replace("'", "''")
        con.execute(f"CREATE VIEW {name} AS SELECT * FROM read_parquet('{escaped}')")
    if matches is not None:
        escaped = str(matches).replace("'", "''")
        con.execute(f"CREATE VIEW matches AS SELECT * FROM read_parquet('{escaped}')")
    return con


def episode_counts(dataset_dir: Path) -> dict[str, int]:
    con = connection(dataset_dir)
    try:
        rows = con.execute(
            "SELECT archetype, count(*) FROM episodes GROUP BY archetype ORDER BY archetype"
        ).fetchall()
    finally:
        con.close()
    return {str(name): int(count) for name, count in rows}


def event_type_counts(dataset_dir: Path) -> dict[str, int]:
    con = connection(dataset_dir)
    try:
        rows = con.execute(
            "SELECT event_type, count(*) FROM events GROUP BY event_type ORDER BY event_type"
        ).fetchall()
    finally:
        con.close()
    return {str(name): int(count) for name, count in rows}


def match_counts(matches_path: Path) -> dict[str, int]:
    escaped = str(matches_path).replace("'", "''")
    con = duckdb.connect()
    try:
        rows = con.execute(
            f"SELECT scope, count(*) FROM read_parquet('{escaped}') GROUP BY scope ORDER BY scope"
        ).fetchall()
    finally:
        con.close()
    return {str(name): int(count) for name, count in rows}


def query(dataset_dir: Path, sql: str, *, matches: Path | None = None) -> list[tuple[Any, ...]]:
    con = connection(dataset_dir, matches=matches)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


__all__ = [
    "connection",
    "episode_counts",
    "event_type_counts",
    "match_counts",
    "query",
]
