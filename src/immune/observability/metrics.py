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

# ---------------------------------------------------------------------------
# Phase 8 pilot signals. Labels stay bounded enums; no operator, employee, user
# or device identifiers are permitted.
# ---------------------------------------------------------------------------

CONSUMER_LAG_SECONDS = Gauge(
    "immune_consumer_lag_seconds",
    "Wall-clock age of the newest unprocessed event for a consumer.",
    ["consumer"],
    registry=REGISTRY,
)

WATERMARK_AGE_SECONDS = Gauge(
    "immune_watermark_age_seconds",
    "Age of the global watermark, by run.",
    ["run_id"],
    registry=REGISTRY,
)

FINALIZATION_LAG_P95_MS = Gauge(
    "immune_finalization_lag_p95_ms",
    "Last observed p95 finalization lag.",
    ["run_id"],
    registry=REGISTRY,
)

CORRECTIONS_TOTAL = Counter(
    "immune_corrections_total",
    "Corrections applied by the event-time engine.",
    ["reason"],
    registry=REGISTRY,
)

OPEN_GAPS = Gauge(
    "immune_open_gaps",
    "Open source gaps for a run.",
    ["run_id"],
    registry=REGISTRY,
)

SNAPSHOT_AGE_SECONDS = Gauge(
    "immune_snapshot_age_seconds",
    "Age of the newest twin snapshot for a run.",
    ["run_id"],
    registry=REGISTRY,
)

NOTIFICATION_FALLBACKS = Counter(
    "immune_notification_fallbacks_total",
    "Notification safety-poll fallbacks.",
    registry=REGISTRY,
)

DEAD_LETTER_DEPTH = Gauge(
    "immune_dead_letter_depth",
    "Unresolved dead letters for a run.",
    ["run_id"],
    registry=REGISTRY,
)

APPROVALS_DUE = Gauge(
    "immune_approvals_due",
    "Approvals in the queue whose SLA due time has passed.",
    registry=REGISTRY,
)

APPROVALS_EXPIRED = Counter(
    "immune_approvals_expired_total",
    "Approvals that expired before a decision.",
    registry=REGISTRY,
)

APPROVAL_SLA_BREACHES = Counter(
    "immune_approval_sla_breaches_total",
    "Approval decisions recorded after their SLA due time.",
    registry=REGISTRY,
)

UNAPPROVED_WRITE_ATTEMPTS = Counter(
    "immune_unapproved_write_attempts_total",
    "Control writes refused because no bound approval was present.",
    registry=REGISTRY,
)

AUDIT_ANCHOR_OK = Gauge(
    "immune_audit_anchor_ok",
    "1 when the latest anchor equals the audit head, 0 when missing or mismatched.",
    registry=REGISTRY,
)

RETENTION_LAST_SUCCESS = Gauge(
    "immune_retention_last_success_timestamp",
    "Unix timestamp of the last successful retention run.",
    registry=REGISTRY,
)

RETENTION_FAILURES = Counter(
    "immune_retention_failures_total",
    "Retention attempts refused or failed before deletion.",
    registry=REGISTRY,
)

PROJECTION_SWAP_STATUS = Gauge(
    "immune_projection_swap_status",
    "1 when the last projection swap succeeded, 0 otherwise.",
    ["direction"],
    registry=REGISTRY,
)

SCENARIO_OFFSET = Gauge(
    "immune_scenario_offset",
    "Last played offset of the demo scenario player.",
    registry=REGISTRY,
)

SCENARIO_STATUS = Gauge(
    "immune_scenario_status",
    "1 for the active scenario player state.",
    ["status"],
    registry=REGISTRY,
)

WMS_UNKNOWN = Counter(
    "immune_wms_unknown_total",
    "WMS write outcomes that could not be confirmed.",
    registry=REGISTRY,
)

WMS_RETRIES = Counter(
    "immune_wms_retries_total",
    "WMS write retries by reason.",
    ["reason"],
    registry=REGISTRY,
)

WMS_RECONCILIATION_OPEN = Gauge(
    "immune_wms_reconciliation_open",
    "Open WMS reconciliation records.",
    registry=REGISTRY,
)

UI_ERRORS = Counter(
    "immune_ui_errors_total",
    "UI page render failures by page.",
    ["page"],
    registry=REGISTRY,
)

UI_RENDER_SECONDS = Histogram(
    "immune_ui_render_seconds",
    "Server-side UI render latency by page.",
    ["page"],
    registry=REGISTRY,
)

UNRESOLVED_CASE_AGE_SECONDS = Gauge(
    "immune_unresolved_case_age_seconds",
    "Age of the oldest unresolved case in the run.",
    ["run_id"],
    registry=REGISTRY,
)

EVIDENCE_COMPLETENESS_RATIO = Gauge(
    "immune_evidence_completeness_ratio",
    "Fraction of alarms with complete evidence cards.",
    registry=REGISTRY,
)

FAMILY_ALARM_RATE = Gauge(
    "immune_detection_family_alarm_rate",
    "Alarms per 1,000 events by detector family.",
    ["family"],
    registry=REGISTRY,
)

SOURCE_LAG_SECONDS = Gauge(
    "immune_source_lag_seconds",
    "Observed lag between the newest event and now by source.",
    ["source"],
    registry=REGISTRY,
)

TRIAGE_VALUE_PER_MINUTE = Gauge(
    "immune_triage_value_per_minute",
    "Last equal-budget triage value per minute.",
    registry=REGISTRY,
)

DR_RPO_SECONDS = Gauge(
    "immune_dr_rpo_seconds",
    "Documented recovery point objective for PostgreSQL and the archive.",
    registry=REGISTRY,
)

DR_RTO_SECONDS = Gauge(
    "immune_dr_rto_seconds",
    "Documented recovery time objective for PostgreSQL and the archive.",
    registry=REGISTRY,
)


def render_metrics() -> bytes:
    return generate_latest(REGISTRY)
