#!/usr/bin/env python3
"""Write the event-contract v1 freeze manifest (FZ1).

Run after ``make schemas`` and before any Phase 2 twin change. The manifest is the committed
SHA-256 of every event schema. The freeze test fails if a schema changes without a new
manifest and ADR.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "contracts" / "events"
MANIFEST = SCHEMAS / "v1-freeze.json"


def manifest_payload() -> dict[str, object]:
    files = sorted(SCHEMAS.glob("*.schema.json"))
    return {
        "contract": "events.v1",
        "schema_version": 1,
        "state_hash_version": "twin.v2",
        "action_log_scopes": ["finalized", "fixed_arrival"],
        "schemas": {
            f"contracts/events/{path.name}": hashlib.sha256(path.read_bytes()).hexdigest()
            for path in files
        },
    }


def write_manifest() -> None:
    MANIFEST.write_text(
        json.dumps(manifest_payload(), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def main() -> int:
    write_manifest()
    print(f"wrote {MANIFEST.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
