"""Baseline metrics for the Phase 0 API and workers."""

from __future__ import annotations

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest

REGISTRY = CollectorRegistry(auto_describe=True)

HTTP_REQUESTS = Counter(
    "immune_http_requests_total",
    "HTTP requests by method, route and status.",
    ["method", "route", "status"],
    registry=REGISTRY,
)

HTTP_LATENCY = Histogram(
    "immune_http_request_seconds",
    "HTTP request latency.",
    ["method", "route"],
    registry=REGISTRY,
)

EVENTS_RECEIVED = Counter(
    "immune_events_received_total",
    "Events received by the gateway, by type and result.",
    ["type", "result"],
    registry=REGISTRY,
)

EVENT_APPEND_LATENCY = Histogram(
    "immune_event_append_seconds",
    "Time spent appending one event to the sink.",
    registry=REGISTRY,
)

READY = Gauge(
    "immune_ready",
    "1 when the process is ready to serve traffic.",
    registry=REGISTRY,
)

DATABASE_UP = Gauge(
    "immune_database_up",
    "1 when the configured database responds to SELECT 1.",
    registry=REGISTRY,
)

AUDIT_CHAIN_OK = Gauge(
    "immune_audit_chain_ok",
    "1 when the last audit-chain verification passed.",
    registry=REGISTRY,
)


def render_metrics() -> bytes:
    return generate_latest(REGISTRY)
