"""Container health check for the idle Phase 0 process stubs."""

from __future__ import annotations

import argparse
import os
import time
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--role", required=True)
    parser.add_argument("--max-age", type=float, default=20.0)
    args = parser.parse_args(argv)
    directory = Path(os.getenv("IMMUNE_HEARTBEAT_DIR", "/tmp/immune"))
    path = directory / f"{args.role}.heartbeat"
    try:
        age = time.time() - path.stat().st_mtime
    except FileNotFoundError:
        return 1
    return 0 if age <= args.max_age else 1


if __name__ == "__main__":
    raise SystemExit(main())
