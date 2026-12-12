from __future__ import annotations

import io
import json
import logging

import pytest

from immune.observability.logging import (
    bind_context,
    clear_context,
    configure_logging,
    find_forbidden_keys,
    get_logger,
)
from immune.observability.metrics import render_metrics

pytestmark = pytest.mark.unit


def test_json_logging_carries_correlation_fields() -> None:
    stream = io.StringIO()
    configure_logging("INFO", stream=stream)
    logger = get_logger("immune.test")
    bind_context(trace_id="trace-1", run_id="run-1", event_id="event-1")
    try:
        logger.info("event_appended", extra={"duplicate": False})
    finally:
        clear_context()
    payload = json.loads(stream.getvalue().strip())
    assert payload["message"] == "event_appended"
    assert payload["trace_id"] == "trace-1"
    assert payload["run_id"] == "run-1"
    assert payload["event_id"] == "event-1"
    assert payload["duplicate"] is False
    logging.getLogger().handlers.clear()


def test_forbidden_keys_are_found_and_redacted() -> None:
    payload = {
        "run_id": "run-1",
        "operator_id": "op-1",
        "nested": {"device_id": "scanner", "notes": "free text", "ok": 1},
        "items": [{"employee_id": "e-1"}],
    }
    findings = find_forbidden_keys(payload)
    assert any("operator_id" in finding for finding in findings)
    assert any("device_id" in finding for finding in findings)
    assert any("notes" in finding for finding in findings)
    assert any("employee_id" in finding for finding in findings)

    stream = io.StringIO()
    configure_logging("INFO", stream=stream)
    get_logger("immune.test").info("payload", extra={"payload": payload})
    logged = json.loads(stream.getvalue().strip())
    assert logged["payload"]["operator_id"] == "[REDACTED]"
    assert logged["payload"]["nested"]["notes"] == "[REDACTED]"
    logging.getLogger().handlers.clear()


def test_metrics_render_baseline_series() -> None:
    body = render_metrics().decode()
    assert "immune_http_requests_total" in body or "immune_http_requests" in body
    assert "immune_ready" in body
    for name in (
        "immune_unresolved_case_age_seconds",
        "immune_evidence_completeness_ratio",
        "immune_detection_family_alarm_rate",
        "immune_source_lag_seconds",
        "immune_triage_value_per_minute",
        "immune_dr_rpo_seconds",
        "immune_dr_rto_seconds",
    ):
        assert name in body
