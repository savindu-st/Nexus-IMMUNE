"""React console BFF and static host (ADR-0038).

The browser talks only to this process. The BFF serves the built SPA and proxies an explicit
allowlist of Query/demo API paths with a server-side role or bearer token. It never exposes the
token, the approver identity, or an arbitrary upstream URL.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import mimetypes
import os
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from immune.ui.client import ApiError, ApiUnavailable, QueryClient
from immune.ui.contract import (
    ALLOWED_QUERY_PARAMS,
    MAX_BODY_BYTES,
    is_allowed_get,
    is_allowed_post,
    role_for,
)

QUERY_URL = os.getenv("IMMUNE_QUERY_URL", "http://127.0.0.1:8000")
DEFAULT_RUN_ID = os.getenv("IMMUNE_RUN_ID", "demo-7day-a")
CSRF_SECRET = os.getenv("IMMUNE_UI_CSRF_SECRET") or secrets.token_hex(32)
DEMO_MODE = os.getenv("IMMUNE_ENV", "demo") == "demo"
APP_VERSION = "2.0"

CSRF_TOKEN = hashlib.sha256(f"{CSRF_SECRET}:ui-session".encode()).hexdigest()

CONTENT_SECURITY_POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "font-src 'self' data:; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; "
    "base-uri 'none'"
)

logger = logging.getLogger("immune.ui")


def session_payload() -> dict[str, Any]:
    return {
        "env": "demo" if DEMO_MODE else "pilot",
        "demo_mode": DEMO_MODE,
        "run_id": DEFAULT_RUN_ID,
        "csrf_token": CSRF_TOKEN,
        "version": APP_VERSION,
    }


def _resolve_static_dir() -> Path:
    configured = os.getenv("IMMUNE_UI_STATIC_DIR")
    if configured:
        return Path(configured).expanduser()
    packaged = Path(__file__).resolve().parent / "static"
    if (packaged / "index.html").is_file():
        return packaged
    local = Path(__file__).resolve().parents[3] / "frontend" / "dist"
    if (local / "index.html").is_file():
        return local
    return packaged


STATIC_DIR = _resolve_static_dir()


def _safe_static_path(path: str) -> Path | None:
    relative = unquote(path).lstrip("/")
    if not relative or relative.endswith("/"):
        relative = f"{relative}index.html"
    if relative.startswith("../") or "/../" in relative:
        return None
    candidate = (STATIC_DIR / relative).resolve()
    try:
        if not candidate.is_relative_to(STATIC_DIR.resolve()):
            return None
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def _content_type(path: Path) -> str:
    suffix = path.suffix.lower()
    overrides = {
        ".js": "text/javascript; charset=utf-8",
        ".mjs": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".html": "text/html; charset=utf-8",
        ".json": "application/json",
        ".svg": "image/svg+xml",
        ".woff2": "font/woff2",
        ".woff": "font/woff",
        ".ico": "image/x-icon",
    }
    return overrides.get(suffix) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def _filtered_params(query: str) -> dict[str, str]:
    parsed = parse_qs(query, keep_blank_values=False)
    filtered: dict[str, str] = {}
    for key, values in parsed.items():
        if key not in ALLOWED_QUERY_PARAMS or not values:
            continue
        filtered[key] = values[0]
    return filtered


def _problem(status: int, code: str, detail: str) -> dict[str, Any]:
    return {"status": status, "code": code, "detail": detail}


BUILD_MISSING_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Console build missing</title>
</head><body><main><h1>Console build missing</h1>
<p>The React console has not been built in this environment.</p>
<p>Run <code>cd frontend &amp;&amp; npm ci &amp;&amp; npm run build</code>,
then restart this process.</p>
<p>Expected static directory: <code>{static_dir}</code></p></main></body></html>"""


class Handler(BaseHTTPRequestHandler):
    server_version = f"immune-ui/{APP_VERSION}"

    # -- response helpers -----------------------------------------------------------------

    def _base_headers(self) -> dict[str, str]:
        return {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
            "Cross-Origin-Opener-Policy": "same-origin",
            "Cross-Origin-Resource-Policy": "same-origin",
            "X-Robots-Tag": "noindex",
            "Content-Security-Policy": CONTENT_SECURITY_POLICY,
        }

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        *,
        content_type: str,
        cache: str = "no-store",
        extra: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        for key, value in self._base_headers().items():
            self.send_header(key, value)
        if extra:
            for key, value in extra.items():
                self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_json(self, status: int, payload: Any, *, cache: str = "no-store") -> None:
        body = json.dumps(payload, sort_keys=True).encode("utf-8")
        self._send_bytes(status, body, content_type="application/json; charset=utf-8", cache=cache)

    def _send_problem(self, status: int, code: str, detail: str) -> None:
        self._send_json(status, _problem(status, code, detail))

    def _send_build_missing(self) -> None:
        body = BUILD_MISSING_PAGE.format(static_dir=str(STATIC_DIR)).encode("utf-8")
        self._send_bytes(503, body, content_type="text/html; charset=utf-8")

    def _send_static(self, path: Path, *, immutable: bool) -> None:
        try:
            body = path.read_bytes()
        except OSError:
            self._send_problem(404, "STATIC_NOT_FOUND", "The requested asset was not found.")
            return
        cache = "public, max-age=31536000, immutable" if immutable else "public, max-age=300"
        self._send_bytes(
            200,
            body,
            content_type=_content_type(path),
            cache=cache,
        )

    def _send_index(self) -> None:
        index = STATIC_DIR / "index.html"
        if not index.is_file():
            self._send_build_missing()
            return
        try:
            body = index.read_bytes()
        except OSError:
            self._send_build_missing()
            return
        self._send_bytes(200, body, content_type="text/html; charset=utf-8", cache="no-store")

    # -- proxy ----------------------------------------------------------------------------

    def _is_csrf_valid(self) -> bool:
        supplied = self.headers.get("X-Immune-CSRF", "")
        return bool(supplied) and hmac.compare_digest(supplied, CSRF_TOKEN)

    def _read_body(self) -> dict[str, Any] | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None
        if length > MAX_BODY_BYTES:
            return None
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return {}
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return None
        return body if isinstance(body, dict) else None

    def _proxy(self, method: str, path: str, query: str) -> None:
        if method == "GET":
            if not is_allowed_get(path):
                self._send_problem(404, "UI_PATH_NOT_ALLOWED", "That console path is not allowed.")
                return
        else:
            if not is_allowed_post(path):
                self._send_problem(404, "UI_PATH_NOT_ALLOWED", "That console path is not allowed.")
                return
            if not DEMO_MODE:
                self._send_problem(404, "NOT_FOUND", "Not found.")
                return
            if not self._is_csrf_valid():
                self._send_problem(403, "CSRF_FAILED", "The request could not be verified.")
                return

        body: dict[str, Any] | None = None
        headers: dict[str, str] = {}
        if method != "GET":
            body = self._read_body()
            if body is None:
                self._send_problem(400, "INVALID_BODY", "The request body is not valid JSON.")
                return
            idempotency = self.headers.get("Idempotency-Key", "").strip()
            if not idempotency:
                self._send_problem(
                    400, "IDEMPOTENCY_KEY_REQUIRED", "An Idempotency-Key is required."
                )
                return
            headers["Idempotency-Key"] = idempotency[:200]

        role = role_for(path)
        params = _filtered_params(query)
        client = QueryClient(QUERY_URL, role=role)
        try:
            payload = client.request(
                method,
                path,
                params=params or None,
                body=body,
                role=role,
                headers=headers or None,
            )
        except ApiError as exc:
            status = exc.status if exc.status in {400, 404, 409, 422} else 502
            self._send_problem(status, exc.code, exc.detail)
            return
        except ApiUnavailable:
            self._send_problem(503, "API_UNAVAILABLE", "The Query API is unavailable.")
            return
        self._send_json(200, payload)

    def _session_payload(self) -> dict[str, Any]:
        return session_payload()

    # -- HTTP methods ---------------------------------------------------------------------

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/healthz":
            self._send_json(200, {"status": "ok", "service": "immune-ui", "version": APP_VERSION})
            return
        if path == "/ui-api/session":
            self._send_json(200, self._session_payload())
            return
        if path.startswith("/ui-api/"):
            self._proxy("GET", path[len("/ui-api") :], parsed.query)
            return
        if path in {"/", "/index.html"}:
            self._send_index()
            return
        static = _safe_static_path(path)
        if static is not None:
            immutable = path.startswith("/assets/")
            self._send_static(static, immutable=immutable)
            return
        if path.startswith("/assets/"):
            self._send_problem(404, "ASSET_NOT_FOUND", "The requested asset was not found.")
            return
        self._send_index()

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path.startswith("/ui-api/"):
            self._proxy("POST", parsed.path[len("/ui-api") :], parsed.query)
            return
        self._send_problem(405, "METHOD_NOT_ALLOWED", "That method is not allowed.")

    def log_message(self, format: str, *args: object) -> None:
        logger.info("%s %s", self.address_string(), format % args)


def main() -> None:
    logging.basicConfig(
        level=os.getenv("IMMUNE_LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    port = int(os.getenv("IMMUNE_UI_PORT", "8501"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    server.daemon_threads = True
    logger.info("console on :%d (static=%s, demo=%s)", port, STATIC_DIR, DEMO_MODE)
    server.serve_forever()


if __name__ == "__main__":
    main()
