#!/usr/bin/env python3
"""Small CLI for the demo control API (start/pause/resume/reset/status).

Used by the Make targets so an operator never has to hand-craft curl requests.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import urllib.request
from typing import Any


def _call(method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    base = os.getenv("IMMUNE_QUERY_URL", "http://127.0.0.1:8000").rstrip("/")
    payload = json.dumps(body or {}).encode() if method == "POST" else None
    headers = {"X-Immune-Demo-Role": "admin", "Accept": "application/json"}
    if method == "POST":
        headers["Content-Type"] = "application/json"
        headers["Idempotency-Key"] = secrets.token_urlsafe(24)
    request = urllib.request.Request(base + path, data=payload, method=method, headers=headers)
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8") or "{}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Control the demo scenario player")
    parser.add_argument(
        "operation", choices=["list", "status", "start", "pause", "resume", "reset"]
    )
    parser.add_argument("scenario", nargs="?", default="demo_7day_a")
    args = parser.parse_args()
    if args.operation == "list":
        payload = _call("GET", "/v1/demo/scenarios")
    elif args.operation == "status":
        payload = _call("GET", f"/v1/demo/scenarios/{args.scenario}")
    else:
        payload = _call("POST", f"/v1/demo/scenarios/{args.scenario}/{args.operation}", {})
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
