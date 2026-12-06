"""Deterministic Parquet I/O through DuckDB.

The evaluation dataset contract is Parquet. DuckDB writes and reads it without a pyarrow
dependency in the runtime (the sandbox's pyarrow wheels clash with the OpenSSL build used by
``hashlib``; see the Phase 3 report). One connection per call keeps the writer isolated.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import duckdb

Column = tuple[str, str]


def write_parquet(
    path: Path,
    columns: Sequence[Column],
    rows: Sequence[dict[str, Any]],
) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    try:
        definitions = ", ".join(f'"{name}" {sql_type}' for name, sql_type in columns)
        con.execute(f"CREATE TABLE data ({definitions})")
        if rows:
            placeholders = ", ".join("?" for _ in columns)
            values = [[row.get(name) for name, _sql_type in columns] for row in rows]
            con.executemany(f"INSERT INTO data VALUES ({placeholders})", values)
        escaped = str(path).replace("'", "''")
        con.execute(f"COPY data TO '{escaped}' (FORMAT PARQUET, COMPRESSION ZSTD)")
    finally:
        con.close()
    return len(rows)


def read_rows(path: Path, *, order_by: str | None = None) -> list[dict[str, Any]]:
    con = duckdb.connect()
    try:
        sql = "SELECT * FROM read_parquet(?)"
        if order_by:
            sql += f" ORDER BY {order_by}"
        cursor = con.execute(sql, [str(path)])
        names = [description[0] for description in cursor.description]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
    finally:
        con.close()


__all__ = ["Column", "read_rows", "write_parquet"]
