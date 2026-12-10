"""HTTP WMS task-context adapter (Phase 8, WMS1 / ADR-0032).

The adapter resolves an HMAC task reference to an expected GTIN. Timeouts, auth failures,
unknown tasks and malformed responses are explicit degraded mode: substitution detection is
skipped and the evidence records the degradation. No task reference, GTIN or response body is
logged.
"""

from __future__ import annotations

import json
import random
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from immune.application.ports import SecretProvider
from immune.domain.ids import GTIN_PATTERN
from immune.observability.logging import get_logger

logger = get_logger("immune.wms.task_context")


@dataclass(frozen=True, slots=True)
class TaskContextHealth:
    degraded: bool
    reason_code: str | None
    cache_entries: int
    last_success_at: float | None


class HttpTaskContext:
    def __init__(
        self,
        *,
        base_url: str,
        token_provider: SecretProvider,
        token_name: str = "wms_token",
        timeout_seconds: float = 2.0,
        retries: int = 2,
        cache_ttl_seconds: float = 300.0,
        verify_tls: bool = True,
        rng: random.Random | None = None,
    ) -> None:
        if not base_url.startswith(("https://", "http://")):
            raise ValueError("WMS base URL must be http(s)")
        self._base = base_url.rstrip("/")
        self._tokens = token_provider
        self._token_name = token_name
        self._timeout = timeout_seconds
        self._retries = max(0, retries)
        self._cache_ttl = cache_ttl_seconds
        self._verify_tls = verify_tls
        self._rng = rng or random.Random(17)
        self._cache: dict[tuple[str, str], tuple[str, float]] = {}
        self._lock = threading.RLock()
        self.degraded = False
        self.degraded_reason: str | None = None
        self.last_success_at: float | None = None

    def _token(self) -> str:
        return self._tokens.require(self._token_name)

    def _get(self, task_id: str) -> str | None:
        token = self._token()
        url = f"{self._base}/tasks/{urllib.parse.quote(task_id, safe='')}"
        request = urllib.request.Request(
            url,
            method="GET",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        )
        context = ssl.create_default_context()
        if not self._verify_tls:
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        for attempt in range(self._retries + 1):
            try:
                with urllib.request.urlopen(
                    request, timeout=self._timeout, context=context
                ) as response:
                    body: Any = json.loads(response.read().decode("utf-8"))
                gtin = body.get("expected_gtin") if isinstance(body, dict) else None
                if not isinstance(gtin, str) or not __import__("re").fullmatch(GTIN_PATTERN, gtin):
                    self._degrade("wms_malformed")
                    return None
                return gtin
            except urllib.error.HTTPError as exc:
                if exc.code in {401, 403}:
                    self._degrade("wms_auth_failed")
                    return None
                if exc.code == 404:
                    self._degrade("wms_task_not_found")
                    return None
                if exc.code == 429 or exc.code >= 500:
                    if attempt < self._retries:
                        self._sleep(attempt)
                        continue
                    self._degrade("wms_unavailable")
                    return None
                self._degrade("wms_unexpected_status")
                return None
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                if attempt < self._retries:
                    self._sleep(attempt)
                    continue
                self._degrade("wms_timeout")
                return None
        return None

    def _sleep(self, attempt: int) -> None:
        base = min(1.0, 0.05 * (2**attempt))
        time.sleep(base * (0.5 + self._rng.random() / 2.0))

    def _degrade(self, reason: str) -> None:
        with self._lock:
            self.degraded = True
            self.degraded_reason = reason

    def expected_gtin(self, run_id: str, task_id: str) -> str | None:
        key = (run_id, task_id)
        now = time.monotonic()
        with self._lock:
            cached = self._cache.get(key)
            if cached is not None and cached[1] > now:
                return cached[0]
        value = self._get(task_id)
        if value is None:
            return None
        with self._lock:
            self._cache[key] = (value, now + self._cache_ttl)
            self.degraded = False
            self.degraded_reason = None
            self.last_success_at = time.time()
        return value

    def health(self) -> TaskContextHealth:
        with self._lock:
            return TaskContextHealth(
                degraded=self.degraded,
                reason_code=self.degraded_reason,
                cache_entries=len(self._cache),
                last_success_at=self.last_success_at,
            )


__all__ = ["HttpTaskContext", "TaskContextHealth"]
