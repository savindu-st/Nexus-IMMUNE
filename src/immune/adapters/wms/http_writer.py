"""HTTP WMS write adapter (Phase 8, WMS2 / ADR-0032).

The adapter maps only the documented external contract. A retry uses the same idempotency key,
and a query-before-retry prevents a lost acknowledgement from double-writing. A timeout, a
connection reset or a malformed body is ``UNKNOWN``, never ``APPLIED``. A 401/403 is
``FAILED`` and is not retried. Payloads, tokens, target hashes and parameter hashes are never
logged.
"""

from __future__ import annotations

import json
import random
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any
from uuid import UUID

from immune.application.ports import CommandState, SecretProvider, WmsCommand, WmsResult
from immune.observability.logging import get_logger
from immune.observability.metrics import WMS_RETRIES, WMS_UNKNOWN

logger = get_logger("immune.wms.writer")

_STATUS_MAP = {
    "applied": CommandState.APPLIED,
    "pending": CommandState.PENDING,
    "failed": CommandState.FAILED,
    "unknown": CommandState.UNKNOWN,
}


class HttpWmsWriter:
    def __init__(
        self,
        *,
        base_url: str,
        token_provider: SecretProvider,
        token_name: str = "wms_token",
        timeout_seconds: float = 2.0,
        max_retries: int = 2,
        verify_tls: bool = True,
        rng: random.Random | None = None,
    ) -> None:
        if not base_url.startswith(("https://", "http://")):
            raise ValueError("WMS base URL must be http(s)")
        self._base = base_url.rstrip("/")
        self._tokens = token_provider
        self._token_name = token_name
        self._timeout = timeout_seconds
        self._max_retries = max(0, max_retries)
        self._verify_tls = verify_tls
        self._rng = rng or random.Random(23)
        self._by_command: dict[UUID, WmsResult] = {}
        self._by_key: dict[str, WmsResult] = {}
        self._lock = threading.RLock()

    def _token(self) -> str:
        return self._tokens.require(self._token_name)

    def _context(self) -> Any:
        import ssl

        if self._verify_tls:
            return ssl.create_default_context()
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        return context

    def _sleep(self, attempt: int) -> None:
        base = min(2.0, 0.1 * (2**attempt))
        time.sleep(base * (0.5 + self._rng.random() / 2.0))

    def _key_prefix(self, key: str) -> str:
        return key[:8]

    def _log(self, command_id: UUID, key: str, state: CommandState, *, attempt: int) -> None:
        logger.info(
            "wms_write_outcome",
            extra={
                "command_id": str(command_id),
                "key_prefix": self._key_prefix(key),
                "state": state.value,
                "attempt": attempt,
            },
        )

    def _query(self, key: str) -> WmsResult | None:
        url = f"{self._base}/stock-commands/{urllib.parse.quote(key, safe='')}"
        request = urllib.request.Request(
            url,
            method="GET",
            headers={"Authorization": f"Bearer {self._token()}", "Accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(
                request, timeout=self._timeout, context=self._context()
            ) as response:
                body: Any = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            return None
        except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError):
            return None
        return self._result_from_body(body, command_id=UUID(int=0))

    def _result_from_body(self, body: Any, *, command_id: UUID) -> WmsResult | None:
        if not isinstance(body, dict):
            return None
        status = body.get("status")
        state = _STATUS_MAP.get(str(status).lower()) if isinstance(status, str) else None
        if state is None:
            return None
        ref = body.get("external_ref")
        return WmsResult(
            command_id=command_id,
            state=state,
            external_ref=str(ref) if isinstance(ref, str) and ref else None,
        )

    def write(self, command: WmsCommand) -> WmsResult:
        key = command.idempotency_key
        with self._lock:
            existing = self._by_key.get(key)
            if existing is not None:
                return existing
        queried = self._query(key)
        if queried is not None:
            result = WmsResult(
                command_id=command.command_id,
                state=queried.state,
                external_ref=queried.external_ref,
            )
            with self._lock:
                self._by_key[key] = result
                self._by_command[command.command_id] = result
            self._log(command.command_id, key, result.state, attempt=0)
            return result

        body = json.dumps(
            {
                "command_id": str(command.command_id),
                "action": command.action_type.value,
                "target": {"hash": command.target_hash.hex()},
                "parameters": dict(command.payload),
            },
            sort_keys=True,
        ).encode("utf-8")
        for attempt in range(self._max_retries + 1):
            request = urllib.request.Request(
                self._base + "/stock-commands",
                data=body,
                method="POST",
                headers={
                    "Authorization": f"Bearer {self._token()}",
                    "Idempotency-Key": key,
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
            )
            try:
                with urllib.request.urlopen(
                    request, timeout=self._timeout, context=self._context()
                ) as response:
                    parsed: Any = json.loads(response.read().decode("utf-8"))
                    if response.status == 202:
                        ref = parsed.get("external_ref") if isinstance(parsed, dict) else None
                        result = WmsResult(
                            command_id=command.command_id,
                            state=CommandState.PENDING,
                            external_ref=str(ref) if isinstance(ref, str) else None,
                        )
                    else:
                        mapped = self._result_from_body(parsed, command_id=command.command_id)
                        if mapped is None:
                            result = WmsResult(
                                command_id=command.command_id, state=CommandState.UNKNOWN
                            )
                            WMS_UNKNOWN.inc()
                        else:
                            result = mapped
            except urllib.error.HTTPError as exc:
                if exc.code in {401, 403}:
                    self._log(command.command_id, key, CommandState.FAILED, attempt=attempt)
                    return WmsResult(command_id=command.command_id, state=CommandState.FAILED)
                if exc.code == 409:
                    WMS_RETRIES.labels("duplicate").inc()
                    duplicate = self._query(key)
                    if duplicate is not None:
                        result = WmsResult(
                            command_id=command.command_id,
                            state=duplicate.state,
                            external_ref=duplicate.external_ref,
                        )
                    else:
                        result = WmsResult(
                            command_id=command.command_id, state=CommandState.UNKNOWN
                        )
                        WMS_UNKNOWN.inc()
                    with self._lock:
                        self._by_key[key] = result
                        self._by_command[command.command_id] = result
                    self._log(command.command_id, key, result.state, attempt=attempt)
                    return result
                if exc.code == 429 or exc.code >= 500:
                    if attempt < self._max_retries:
                        duplicate = self._query(key)
                        if duplicate is not None:
                            result = WmsResult(
                                command_id=command.command_id,
                                state=duplicate.state,
                                external_ref=duplicate.external_ref,
                            )
                            with self._lock:
                                self._by_key[key] = result
                                self._by_command[command.command_id] = result
                            self._log(command.command_id, key, result.state, attempt=attempt)
                            return result
                        WMS_RETRIES.labels("status").inc()
                        self._sleep(attempt)
                        continue
                    result = WmsResult(command_id=command.command_id, state=CommandState.UNKNOWN)
                    WMS_UNKNOWN.inc()
                    with self._lock:
                        self._by_key[key] = result
                        self._by_command[command.command_id] = result
                    self._log(command.command_id, key, result.state, attempt=attempt)
                    return result
                result = WmsResult(command_id=command.command_id, state=CommandState.UNKNOWN)
                WMS_UNKNOWN.inc()
                with self._lock:
                    self._by_key[key] = result
                    self._by_command[command.command_id] = result
                self._log(command.command_id, key, result.state, attempt=attempt)
                return result
            except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError):
                if attempt < self._max_retries:
                    duplicate = self._query(key)
                    if duplicate is not None:
                        result = WmsResult(
                            command_id=command.command_id,
                            state=duplicate.state,
                            external_ref=duplicate.external_ref,
                        )
                        with self._lock:
                            self._by_key[key] = result
                            self._by_command[command.command_id] = result
                        self._log(command.command_id, key, result.state, attempt=attempt)
                        return result
                    WMS_RETRIES.labels("timeout").inc()
                    self._sleep(attempt)
                    continue
                result = WmsResult(command_id=command.command_id, state=CommandState.UNKNOWN)
                WMS_UNKNOWN.inc()
                with self._lock:
                    self._by_key[key] = result
                    self._by_command[command.command_id] = result
                self._log(command.command_id, key, result.state, attempt=attempt)
                return result
            with self._lock:
                self._by_key[key] = result
                self._by_command[command.command_id] = result
            self._log(command.command_id, key, result.state, attempt=attempt)
            return result
        result = WmsResult(command_id=command.command_id, state=CommandState.UNKNOWN)
        WMS_UNKNOWN.inc()
        return result

    def get(self, command_id: UUID) -> WmsResult | None:
        with self._lock:
            return self._by_command.get(command_id)


__all__ = ["HttpWmsWriter"]
