"""Deterministic fake WMS HTTP server for adapter fault tests (Phase 8, WMS4).

No external network is used. The server records every accepted write and can simulate a lost
acknowledgement (the write is accepted, then the response is dropped) so a retry with the same
idempotency key must query first and never double-write.
"""

from __future__ import annotations

import contextlib
import json
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse


@dataclass
class FakeWmsState:
    mode: str = "success"
    token: str = "wms-test-token"
    writes: int = 0
    queries: int = 0
    by_key: dict[str, dict[str, Any]] = field(default_factory=dict)
    lock: threading.RLock = field(default_factory=threading.RLock)
    expected_gtin: str = "01234567890123"
    task_calls: int = 0
    statuses: list[int] = field(default_factory=list)


class _Handler(BaseHTTPRequestHandler):
    state: FakeWmsState

    def log_message(self, format: str, *args: object) -> None:
        return

    def _json(self, status: int, body: dict[str, Any]) -> None:
        payload = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.state.statuses.append(status)
        self.end_headers()
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):
            self.wfile.write(payload)

    def _authorized(self) -> bool:
        return self.headers.get("Authorization") == f"Bearer {self.state.token}"

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if not self._authorized():
            self._json(401, {"error": "unauthorized"})
            return
        if parsed.path.startswith("/tasks/"):
            self.state.task_calls += 1
            if self.state.mode == "task_timeout":
                time.sleep(0.3)
            if self.state.mode == "task_missing":
                self._json(404, {"error": "not found"})
                return
            self._json(200, {"expected_gtin": self.state.expected_gtin})
            return
        if parsed.path.startswith("/stock-commands/"):
            key = parsed.path.rsplit("/", 1)[-1]
            with self.state.lock:
                self.state.queries += 1
                existing = self.state.by_key.get(key)
            if existing is None:
                self._json(404, {"error": "not found"})
                return
            if self.state.mode == "malformed_lookup":
                payload = b"{not-json"
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.state.statuses.append(200)
                self.end_headers()
                self.wfile.write(payload)
                return
            self._json(200, existing)
            return
        self._json(404, {"error": "not found"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/stock-commands":
            self._json(404, {"error": "not found"})
            return
        if not self._authorized():
            self._json(401, {"error": "unauthorized"})
            return
        key = self.headers.get("Idempotency-Key")
        if not key:
            self._json(422, {"error": "idempotency key required"})
            return
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        mode = self.state.mode
        if mode == "malformed":
            payload = b"{not-json"
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.state.statuses.append(200)
            self.end_headers()
            self.wfile.write(payload)
            return
        if mode == "server_error":
            with self.state.lock:
                self.state.writes += 1
            self._json(500, {"error": "boom"})
            return
        if mode == "timeout_no_record":
            # The request never reached durable storage and the response is lost.
            time.sleep(0.3)
            self.close_connection = True
            self.connection.close()
            return
        with self.state.lock:
            existing = self.state.by_key.get(key)
            if existing is not None:
                self._json(409, {"error": "duplicate"})
                return
            self.state.writes += 1
            record = {
                "status": "applied",
                "external_ref": f"fake:{key[:8]}",
                "request": body,
            }
            self.state.by_key[key] = record
        if mode == "timeout":
            time.sleep(0.3)
            self._json(200, record)
            return
        if mode == "lost_ack":
            # The write is accepted but the response is lost. Closing the connection makes
            # urllib raise; the client must query the key before retrying.
            self.close_connection = True
            self.connection.close()
            return
        if mode == "pending":
            record["status"] = "pending"
            with self.state.lock:
                self.state.by_key[key] = record
            self._json(202, record)
            return
        self._json(200, record)


class FakeWmsServer:
    def __init__(self, mode: str = "success") -> None:
        self.state = FakeWmsState(mode=mode)
        handler = type("FakeWmsHandler", (_Handler,), {"state": self.state})
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    def __enter__(self) -> FakeWmsServer:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=2)


__all__ = ["FakeWmsServer", "FakeWmsState"]
