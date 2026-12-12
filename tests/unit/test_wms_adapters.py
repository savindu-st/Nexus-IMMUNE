from __future__ import annotations

import logging
from uuid import uuid4

import pytest

from immune.adapters.secrets import EnvSecretProvider
from immune.adapters.wms.http_task_context import HttpTaskContext
from immune.adapters.wms.http_writer import HttpWmsWriter
from immune.adapters.wms.task_context import JsonTaskContext
from immune.application.ports import CommandState, WmsCommand
from immune.domain.events import ActionType
from tests.fixtures.fake_wms import FakeWmsServer

pytestmark = pytest.mark.wms

WMS_AUTH_VALUE = "wms-test-token"


def _command(key: str = "key-1234567890") -> WmsCommand:
    return WmsCommand(
        command_id=uuid4(),
        run_id="run-wms-test",
        approval_id=uuid4(),
        action_type=ActionType.ADJUSTMENT,
        idempotency_key=key,
        target_hash=b"\x01" * 32,
        parameters_hash=b"\x02" * 32,
        payload={"gtin": "01234567890123", "qty": "1.000"},
    )


def _writer(server: FakeWmsServer, **kwargs: object) -> HttpWmsWriter:
    return HttpWmsWriter(
        base_url=server.base_url,
        token_provider=EnvSecretProvider({"IMMUNE_WMS_TOKEN": WMS_AUTH_VALUE}),
        token_name="wms_token",
        timeout_seconds=0.15,
        max_retries=2,
        **kwargs,
    )


def test_success_maps_applied_and_uses_external_idempotency() -> None:
    with FakeWmsServer("success") as server:
        result = _writer(server).write(_command())
        assert result.state is CommandState.APPLIED
        assert result.external_ref and result.external_ref.startswith("fake:")
        assert server.state.writes == 1


def test_timeout_query_recovers_the_write_without_a_second_write() -> None:
    with FakeWmsServer("timeout") as server:
        result = _writer(server).write(_command("key-timeout"))
        assert result.state is CommandState.APPLIED
        # The first request was accepted before the timeout; query-before-retry finds it.
        assert server.state.writes == 1


def test_timeout_with_no_persisted_write_is_unknown() -> None:
    with FakeWmsServer("timeout_no_record") as server:
        result = _writer(server).write(_command("key-timeout-none"))
        assert result.state is CommandState.UNKNOWN


def test_lost_acknowledgement_is_recovered_by_query_before_retry() -> None:
    with FakeWmsServer("lost_ack") as server:
        result = _writer(server).write(_command("key-lost"))
        assert result.state is CommandState.APPLIED
        assert server.state.writes == 1
        assert server.state.queries >= 1


def test_duplicate_delivery_queries_and_does_not_write_twice() -> None:
    with FakeWmsServer("success") as server:
        writer = _writer(server)
        command = _command("key-duplicate")
        first = writer.write(command)
        second = writer.write(command)
        assert first.state is CommandState.APPLIED
        assert second.state is CommandState.APPLIED
        assert server.state.writes == 1


def test_server_error_retries_then_unknown() -> None:
    with FakeWmsServer("server_error") as server:
        result = _writer(server).write(_command("key-500"))
        assert result.state is CommandState.UNKNOWN
        assert server.state.writes >= 1
        assert server.state.statuses.count(500) >= 1


def test_pending_202_maps_pending() -> None:
    with FakeWmsServer("pending") as server:
        result = _writer(server).write(_command("key-pending"))
        assert result.state is CommandState.PENDING


def test_malformed_response_is_unknown() -> None:
    with FakeWmsServer("malformed") as server:
        result = _writer(server).write(_command("key-malformed"))
        assert result.state is CommandState.UNKNOWN


def test_auth_failure_is_failed_without_retry() -> None:
    with FakeWmsServer("success") as server:
        writer = HttpWmsWriter(
            base_url=server.base_url,
            token_provider=EnvSecretProvider({"IMMUNE_WMS_TOKEN": "wrong"}),
            token_name="wms_token",
            timeout_seconds=0.15,
            max_retries=2,
        )
        result = writer.write(_command("key-auth"))
        assert result.state is CommandState.FAILED
        assert server.state.writes == 0


def test_credentials_are_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    with FakeWmsServer("success") as server:
        _writer(server).write(_command("key-log"))
    assert WMS_AUTH_VALUE not in caplog.text


def test_task_context_success_cache_and_missing() -> None:
    with FakeWmsServer("success") as server:
        context = HttpTaskContext(
            base_url=server.base_url,
            token_provider=EnvSecretProvider({"IMMUNE_WMS_TOKEN": WMS_AUTH_VALUE}),
            token_name="wms_token",
            timeout_seconds=0.15,
        )
        assert context.expected_gtin("run-a", "task-1") == "01234567890123"
        assert context.expected_gtin("run-a", "task-1") == "01234567890123"
        assert server.state.task_calls == 1
        assert context.health().degraded is False
    with FakeWmsServer("task_missing") as server:
        context = HttpTaskContext(
            base_url=server.base_url,
            token_provider=EnvSecretProvider({"IMMUNE_WMS_TOKEN": WMS_AUTH_VALUE}),
            token_name="wms_token",
            timeout_seconds=0.15,
        )
        assert context.expected_gtin("run-a", "task-2") is None
        assert context.health().degraded is True


def test_task_context_timeout_is_explicit_degraded_mode() -> None:
    with FakeWmsServer("task_timeout") as server:
        context = HttpTaskContext(
            base_url=server.base_url,
            token_provider=EnvSecretProvider({"IMMUNE_WMS_TOKEN": WMS_AUTH_VALUE}),
            token_name="wms_token",
            timeout_seconds=0.05,
            retries=0,
        )
        assert context.expected_gtin("run-a", "task-3") is None
        health = context.health()
        assert health.degraded is True
        assert health.reason_code == "wms_timeout"


def test_json_and_http_task_context_parity() -> None:
    tasks = {("run-a", "task-1"): "01234567890123"}
    json_context = JsonTaskContext(tasks)
    with FakeWmsServer("success") as server:
        http_context = HttpTaskContext(
            base_url=server.base_url,
            token_provider=EnvSecretProvider({"IMMUNE_WMS_TOKEN": WMS_AUTH_VALUE}),
            token_name="wms_token",
            timeout_seconds=0.15,
        )
        for key in tasks:
            assert json_context.expected_gtin(*key) == http_context.expected_gtin(*key)
        assert http_context.health().degraded is False
    assert json_context.expected_gtin("run-a", "task-missing") is None
    with FakeWmsServer("task_missing") as server:
        degraded = HttpTaskContext(
            base_url=server.base_url,
            token_provider=EnvSecretProvider({"IMMUNE_WMS_TOKEN": WMS_AUTH_VALUE}),
            token_name="wms_token",
            timeout_seconds=0.15,
        )
        assert degraded.expected_gtin("run-a", "task-missing") is None
        assert degraded.health().degraded is True
