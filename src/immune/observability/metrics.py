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

PIPELINE_EVENTS_PROCESSED = Counter(
    "immune_pipeline_events_processed_total",
    "Events folded into the twin by the Phase 1 pipeline.",
    registry=REGISTRY,
)

PIPELINE_LATENCY_P95 = Gauge(
    "immune_pipeline_processing_latency_p95_ms",
    "Last observed p95 processing latency (live_updated_at - ingested_at).",
    registry=REGISTRY,
)

CASES_OPENED = Counter(
    "immune_cases_opened_total",
    "Cases opened by the innate rules.",
    registry=REGISTRY,
)

SHADOW_ACTIONS = Counter(
    "immune_shadow_actions_total",
    "Shadow-control intents recorded; no approval is reserved or consumed.",
    registry=REGISTRY,
)

DETECTION_ALARMS = Counter(
    "immune_detection_alarms_total",
    "Phase 4 alarms by family, archetype and case disposition.",
    ["family", "archetype_family", "disposition"],
    registry=REGISTRY,
)

DETECTION_CANDIDATES = Counter(
    "immune_detection_candidates_total",
    "Phase 4 candidate windows admitted by stage.",
    ["stage"],
    registry=REGISTRY,
)

DETECTION_LATENCY = Histogram(
    "immune_detection_scoring_seconds",
    "Phase 4 detection pipeline scoring latency.",
    registry=REGISTRY,
)

DETECTION_EVIDENCE_GAPS = Counter(
    "immune_detection_evidence_gaps_total",
    "Alarms that did not carry a complete evidence card.",
    registry=REGISTRY,
)

DETECTION_CALIBRATION_ECE = Gauge(
    "immune_detection_calibration_ece",
    "Last measured per-family expected calibration error.",
    ["family"],
    registry=REGISTRY,
)

DETECTION_ACTIVE_ARTIFACT_AGE = Gauge(
    "immune_detection_active_artifact_age_seconds",
    "Age of the active artifact pointer; filled by the registry read model.",
    ["family", "scope"],
    registry=REGISTRY,
)

TRIAGE_PLANS = Counter(
    "immune_triage_plans_total",
    "Phase 5 plans emitted or revised.",
    ["outcome"],
    registry=REGISTRY,
)

TRIAGE_PLAN_SECONDS = Histogram(
    "immune_triage_plan_seconds",
    "Time spent building one capacity-constrained plan.",
    registry=REGISTRY,
)

TRIAGE_PLAN_ITEMS = Counter(
    "immune_triage_plan_items_total",
    "Plan items by disposition and reason.",
    ["disposition", "reason"],
    registry=REGISTRY,
)

APPROVALS = Counter(
    "immune_approvals_total",
    "Approval decisions by action and outcome.",
    ["action", "result"],
    registry=REGISTRY,
)

CONTROL_COMMANDS = Counter(
    "immune_control_commands_total",
    "Control-writer commands by terminal or intermediate status.",
    ["status"],
    registry=REGISTRY,
)

RECONCILIATION_OPEN = Gauge(
    "immune_reconciliation_open",
    "Open control-writer reconciliations for a run.",
    ["run_id"],
    registry=REGISTRY,
)

LEARNING_LABELS = Counter(
    "immune_learning_labels_total",
    "Case labels ingested by source and outcome.",
    ["source", "outcome", "result"],
    registry=REGISTRY,
)

LEARNING_TRUTH_REJECTED = Counter(
    "immune_learning_truth_labels_rejected_total",
    "Truth-source label attempts rejected at the learning boundary; must stay zero.",
    registry=REGISTRY,
)

LEARNING_FITNESS_UPDATES = Counter(
    "immune_learning_fitness_updates_total",
    "Fitness aggregate updates by family and credit kind.",
    ["family", "credit_kind"],
    registry=REGISTRY,
)

LEARNING_MEMORY_UPDATES = Counter(
    "immune_learning_memory_updates_total",
    "Signature-memory updates by archetype family.",
    ["archetype_family"],
    registry=REGISTRY,
)

LEARNING_CHECKPOINTS = Counter(
    "immune_learning_checkpoints_total",
    "Learning checkpoints by terminal status.",
    ["status"],
    registry=REGISTRY,
)

LEARNING_CANDIDATES = Counter(
    "immune_learning_candidates_total",
    "Checkpoint candidates by family and decision.",
    ["family", "decision", "reason"],
    registry=REGISTRY,
)

LEARNING_PROMOTIONS = Counter(
    "immune_learning_promotions_total",
    "Registry promotions and rollbacks from the learning path.",
    ["family", "action"],
    registry=REGISTRY,
)

LEARNING_RETIREMENTS = Counter(
    "immune_learning_retirements_total",
    "Family retirement and reinstatement actions.",
    ["family", "action"],
    registry=REGISTRY,
)

LEARNING_AUDIT_SAMPLES = Counter(
    "immune_learning_audit_samples_total",
    "Audit samples by stratum status.",
    ["status"],
    registry=REGISTRY,
)

LEARNING_AUDIT_COVERAGE = Gauge(
    "immune_learning_audit_coverage_ratio",
    "Completed audit samples divided by planned samples for a run and shift.",
    ["run_id", "shift_key"],
    registry=REGISTRY,
)

LEARNING_IPW_RECALL = Gauge(
    "immune_learning_ipw_recall",
    "Inverse-probability-weighted recall estimate for a run and shift.",
    ["run_id", "shift_key"],
    registry=REGISTRY,
)

LEARNING_CHECKPOINT_SECONDS = Histogram(
    "immune_learning_checkpoint_seconds",
    "Time spent executing one learning checkpoint.",
    registry=REGISTRY,
)

LEARNING_LABEL_SECONDS = Histogram(
    "immune_learning_label_seconds",
    "Time spent applying one case label to fitness and memory.",
    registry=REGISTRY,
)

LEARNING_MEMORY_LOOKUP_SECONDS = Histogram(
    "immune_learning_memory_lookup_seconds",
    "Time spent looking up signature memory for a case.",
    registry=REGISTRY,
)


def render_metrics() -> bytes:
    return generate_latest(REGISTRY)
