"""HTTP client used by the console BFF to reach the Query/demo API."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

QUERY_URL = os.getenv("IMMUNE_QUERY_URL", "http://127.0.0.1:8000")
QUERY_TIMEOUT = 5.0


class ApiUnavailable(Exception):
    """The Query API could not be reached."""


class ApiError(Exception):
    """The Query API returned an error problem."""

    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail


def _auth_token() -> str | None:
    token = os.getenv("IMMUNE_QUERY_TOKEN")
    token_file = os.getenv("IMMUNE_QUERY_TOKEN_FILE")
    if not token and token_file:
        try:
            token = Path(token_file).read_text(encoding="utf-8").strip()
        except OSError:
            token = None
    return token or None


class QueryClient:
    """The only way the BFF reaches the system: the versioned Query/demo API."""

    def __init__(
        self,
        base_url: str = QUERY_URL,
        *,
        role: str = "viewer",
        timeout: float = QUERY_TIMEOUT,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.role = role
        self.timeout = timeout

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        role: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        url = self.base_url + path
        if params:
            url += "?" + urlencode(
                {key: value for key, value in params.items() if value is not None}
            )

        payload = None
        request_headers = {"Accept": "application/json"}
        if method != "GET":
            payload = json.dumps(body or {}, sort_keys=True).encode("utf-8")
            request_headers["Content-Type"] = "application/json"
        if (role or self.role) != "none":
            request_headers["X-Immune-Demo-Role"] = role or self.role
        token = _auth_token()
        if token:
            request_headers["Authorization"] = f"Bearer {token}"
            request_headers.pop("X-Immune-Demo-Role", None)
        if headers:
            request_headers.update(headers)

        request = Request(url, data=payload, method=method, headers=request_headers)
        try:
            with urlopen(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except HTTPError as exc:
            try:
                problem = json.loads(exc.read().decode("utf-8") or "{}")
            except ValueError:
                problem = {}
            raise ApiError(
                exc.code,
                str(problem.get("code") or "HTTP_ERROR"),
                str(problem.get("detail") or "The request failed."),
            ) from exc
        except (URLError, TimeoutError, ConnectionError) as exc:
            raise ApiUnavailable("The Query API is unavailable.") from exc
