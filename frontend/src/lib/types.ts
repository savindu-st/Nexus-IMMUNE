export type Nullable<T> = T | null;

export type CaseStatus =
  | "OPEN"
  | "TRIAGED"
  | "AWAITING_APPROVAL"
  | "ACTIONED"
  | "CLOSED_CONFIRMED"
  | "CLOSED_REJECTED"
  | "SUPERSEDED"
  | "EXPIRED";

export type ActionLevel = "L1_observe" | "L2_count" | "L3_quarantine" | "L4_freeze";

export type ExecutionMode = "shadow" | "assisted";

export interface Session {
  env: string;
  demo_mode: boolean;
  run_id: string;
  csrf_token: string;
  version?: string;
}

export interface CaseSummary {
  case_id: string;
  run_id: string;
  case_key: string;
  status: CaseStatus;
  version: number;
  provisional_basis: boolean;
  created_at: string;
  primary_archetype?: Nullable<string>;
  episode_count?: number;
  severity?: Nullable<string>;
  priority?: Nullable<string>;
  action?: Nullable<ActionLevel>;
  execution_mode?: Nullable<ExecutionMode>;
  cooldown_until?: Nullable<string>;
  approval_due_at?: Nullable<string>;
}

export interface CaseDetail extends CaseSummary {
  resolved_location_id?: Nullable<string>;
  parent_case_id?: Nullable<string>;
  first_seen?: Nullable<string>;
  last_seen?: Nullable<string>;
  approval_ref?: Nullable<string>;
  approver_role?: Nullable<string>;
  evidence_version?: number;
  canonical_state_revision?: Nullable<number>;
  finalized_at?: Nullable<string>;
  superseded_by_correction_id?: Nullable<string>;
  plan_revision_required?: boolean;
  reconciliation_required?: boolean;
  lot_id?: Nullable<string>;
  zone_id?: Nullable<string>;
  window_start?: Nullable<string>;
  window_end?: Nullable<string>;
  closed_at?: Nullable<string>;
  close_reason?: Nullable<string>;
  last_plan_id?: Nullable<string>;
  suppression_reason?: Nullable<string>;
  suppression_expires_at?: Nullable<string>;
}

export interface CasePage {
  items: CaseSummary[];
  next_cursor: Nullable<string>;
}

export interface DetectorEvidence {
  family?: Nullable<string>;
  calibrated_probability?: Nullable<string>;
  baseline_context?: Nullable<string>;
  shrinkage?: Nullable<string>;
  effective_sample?: Nullable<string>;
}

export interface EvidenceItem {
  version: number;
  reason_code: string;
  state_revision: number;
  aggregate_version: number;
  state_hash: string;
  gtin?: Nullable<string>;
  location_id?: Nullable<string>;
  lot_id?: Nullable<string>;
  qty?: Nullable<string>;
  deadline?: Nullable<string>;
  provisional: boolean;
  detector?: Nullable<DetectorEvidence>;
}

export interface EvidencePage {
  items: EvidenceItem[];
  next_cursor: Nullable<string>;
}

export interface CaseTask {
  action?: Nullable<string>;
  assigned_role?: Nullable<string>;
  status?: Nullable<string>;
  due_at?: Nullable<string>;
}

export interface CaseTaskPage {
  items: CaseTask[];
}

export interface ApprovalQueueItem {
  approval_id?: string;
  case_id?: string;
  case_key?: string;
  plan_id?: string;
  action?: Nullable<ActionLevel>;
  severity?: Nullable<string>;
  priority?: Nullable<string>;
  probability?: Nullable<string>;
  benefit_cents?: Nullable<number>;
  approval_due_at?: Nullable<string>;
  approved_by_role?: Nullable<string>;
}

export interface ApprovalQueuePage {
  items: ApprovalQueueItem[];
}

export interface AlarmItem {
  family?: Nullable<string>;
  archetype_family?: Nullable<string>;
  gtin?: Nullable<string>;
  location_key?: Nullable<string>;
  calibrated_probability?: Nullable<string>;
  state_revision?: Nullable<number>;
  raised_at?: Nullable<string>;
  provisional?: boolean;
}

export interface AlarmPage {
  items: AlarmItem[];
  next_cursor?: Nullable<string>;
}

export interface WatermarkSource {
  source_id: string;
  status: "UNKNOWN" | "HEALTHY" | "SLOW" | "DATA_GAP";
  last_seen?: Nullable<string>;
  watermark?: Nullable<string>;
  event_count: number;
  lag_seconds?: number;
}

export interface WatermarkSnapshot {
  run_id: string;
  global_watermark: Nullable<string>;
  tick_index: number;
  sources: WatermarkSource[];
  gaps: Array<Record<string, unknown>>;
}

export interface RunMetrics {
  run_id: string;
  events_ingested: number;
  cases_open: number;
  cases_closed: number;
  audit_chain_ok: boolean;
  processing_latency_p95_ms?: number;
  correction_rate?: number;
  events_processed?: number;
  events_live_updated?: number;
  finalization_lag_p50_ms?: number;
  finalization_lag_p95_ms?: number;
  watermark_age_seconds?: number;
  correction_count?: number;
  replay_length?: number;
  snapshot_age_seconds?: number;
  notify_fallbacks?: number;
  open_gaps?: number;
  dead_letter_depth?: number;
  state_revision?: number;
  state_hash_version?: string;
}

export interface PlanItem {
  case_id: string;
  disposition?: "selected" | "deferred" | "suppressed";
  rank?: number;
  priority: string;
  benefit_cents?: number;
  adjusted_benefit_cents?: number;
  minutes: number;
  action: ActionLevel;
  reason_code: string;
  severity?: Nullable<string>;
  probability?: Nullable<string>;
  value_at_risk_cents?: number;
  cost_none_cents?: number;
  cost_action_cents?: number;
  expires_at?: Nullable<string>;
  near_tie?: boolean;
  capacity_overrun?: boolean;
}

export interface ActionPlan {
  plan_id: string;
  run_id: string;
  revision: number;
  previous_plan_id?: Nullable<string>;
  shift_key?: string;
  shift_start?: Nullable<string>;
  shift_end?: Nullable<string>;
  policy_version?: string;
  policy_hash?: string;
  plan_hash?: string;
  capacity?: Record<string, number>;
  items?: PlanItem[];
  created_at?: string;
  capacity_minutes: number;
  selected: PlanItem[];
  deferred: PlanItem[];
  suppressed: PlanItem[];
}

export interface PlanPage {
  items: ActionPlan[];
  next_cursor: Nullable<string>;
}

export interface FitnessRow {
  family?: Nullable<string>;
  artifact_id?: Nullable<string>;
  tp?: number;
  fp?: number;
  excluded?: number;
  fitness?: Nullable<string>;
  cost_fitness?: Nullable<string>;
}

export interface MemoryRow {
  archetype_family?: Nullable<string>;
  detector_family?: Nullable<string>;
  zone_key?: Nullable<string>;
  hit_count?: number;
  severity_uplift?: Nullable<string>;
  prefill_action?: Nullable<string>;
}

export interface Checkpoint {
  checkpoint_id?: string;
  simulated_day?: number;
  status?: string;
  candidates_evaluated?: number;
  summary?: { promoted?: unknown[] } | null;
}

export interface AuditCoverage {
  planned?: number;
  completed?: number;
  coverage?: number;
}

export interface AuditIpw {
  recall?: number;
  recall_lower?: number;
  recall_upper?: number;
}

export interface LearningAudit {
  coverage?: AuditCoverage;
  ipw?: AuditIpw;
}

export interface LearningReport {
  run_id: string;
  mode: "frozen" | "learning" | string;
  policy_version?: string;
  config_hash?: string;
  fitness: FitnessRow[];
  memory: MemoryRow[];
  checkpoints: Checkpoint[];
  censoring: { open_cases?: number; censored?: number; labelled?: number };
  labels?: Record<string, unknown>;
  audit?: LearningAudit | null;
}

export interface AuditEntry {
  seq: number;
  run_id: string;
  event_type: string;
  actor_role: string;
  payload: Record<string, unknown>;
  prev_hash: string;
  entry_hash: string;
  occurred_at: string;
}

export interface AuditPage {
  items: AuditEntry[];
  next_cursor: Nullable<string>;
}

export interface AuditAnchor {
  anchor_seq?: number;
  head_hash?: string;
  anchored_at?: string;
  sink?: string;
}

export interface AuditVerification {
  run_id: string;
  audit_chain_ok: boolean;
  head_hash: Nullable<string>;
  audit_anchor_ok: Nullable<boolean>;
  anchor_status: "ok" | "mismatch" | "unverified";
  latest_anchor: Nullable<AuditAnchor>;
  anchor_reason?: Nullable<string>;
}

export interface ScenarioDefinition {
  name?: string;
  seed?: number;
  days?: number;
  noise_profile?: string;
  [key: string]: unknown;
}

export interface ScenarioState {
  scenario_id: string;
  run_id: Nullable<string>;
  status: "idle" | "running" | "paused" | "completed" | "failed";
  offset: number;
  speed: number;
  elapsed_seconds?: number;
  started_at?: Nullable<string>;
  updated_at?: Nullable<string>;
  last_error?: Nullable<string>;
  scenario?: ScenarioDefinition;
}

export interface ScenarioList {
  items: ScenarioState[];
  next_cursor: Nullable<string>;
}

export type ScenarioAction = "start" | "pause" | "resume" | "reset";

export interface Problem {
  type?: string;
  title?: string;
  status?: number;
  detail?: string;
  instance?: string;
  code?: string;
  trace_id?: string;
}

export interface QueueFilters {
  status?: string;
  archetype_family?: string;
  cursor?: string;
}
