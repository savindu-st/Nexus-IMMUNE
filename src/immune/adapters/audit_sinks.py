"""External anchor sinks (Phase 8, ADR-0034).

The file sink writes one canonical JSON line per anchor; stdout is for a container log sink;
the webhook sink posts the same line with a bounded timeout. No secret is ever placed in a
URL or in the record.
"""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path
from typing import Any

from immune.domain.audit import AnchorRecord


class FileAnchorSink:
    def __init__(self, path: Path) -> None:
        self._path = Path(path)

    def write(self, record: AnchorRecord) -> str | None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record.to_dict(), sort_keys=True) + "\n")
            handle.flush()
        return f"file:{self._path}"


class StdoutAnchorSink:
    def write(self, record: AnchorRecord) -> str | None:
        print(json.dumps(record.to_dict(), sort_keys=True), flush=True)
        return "stdout"


class WebhookAnchorSink:
    def __init__(self, url: str, *, timeout_seconds: float = 5.0) -> None:
        if not url.startswith(("https://", "http://")):
            raise ValueError("webhook anchor URL must be http(s)")
        self._url = url
        self._timeout = timeout_seconds

    def write(self, record: AnchorRecord) -> str | None:
        body = json.dumps(record.to_dict(), sort_keys=True).encode("utf-8")
        request = urllib.request.Request(
            self._url,
            data=body,
            method="POST",
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=self._timeout) as response:
            payload: Any = json.loads(response.read().decode("utf-8") or "{}")
        if isinstance(payload, dict) and isinstance(payload.get("external_ref"), str):
            return str(payload["external_ref"])[:256]
        return f"webhook:{response.status}"


def sink_writer(kind: str, *, out: Path | None = None, webhook_url: str | None = None) -> Any:
    if kind == "file":
        if out is None:
            raise ValueError("the file anchor sink requires --out")
        return FileAnchorSink(out)
    if kind == "stdout":
        return StdoutAnchorSink()
    if kind == "webhook":
        if not webhook_url:
            raise ValueError("the webhook anchor sink requires --webhook-url")
        return WebhookAnchorSink(webhook_url)
    raise ValueError(f"unsupported anchor sink: {kind}")


__all__ = [
    "FileAnchorSink",
    "StdoutAnchorSink",
    "WebhookAnchorSink",
    "sink_writer",
]
