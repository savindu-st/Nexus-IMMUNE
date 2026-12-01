#!/usr/bin/env python3
"""Write committed JSON Schema files from the Pydantic boundary models."""

from __future__ import annotations

import sys
from pathlib import Path

from immune.contract_schemas import all_schema_files


def main(argv: list[str] | None = None) -> int:
    root = Path(argv[0]) if argv else Path(__file__).resolve().parents[1]
    files = all_schema_files()
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current != content:
            path.write_text(content, encoding="utf-8")
            print(f"wrote {relative}")
    print(f"{len(files)} schema files up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
