export const runId = "run-a";

export const caseSummary = {
  case_id: "0192f4c1-0000-7000-8000-0000000000c1",
  run_id: runId,
  case_key: `${runId}|01234567890123|DOCK-1|phantom_receipt`,
  status: "OPEN",
  version: 3,
  primary_archetype: "phantom_receipt",
  provisional_basis: true,
  created_at: "2026-01-05T08:00:00Z",
  episode_count: 2,
  severity: "0.82",
  priority: "0.41",
  action: "L2_count",
  execution_mode: "shadow",
  approval_due_at: "2026-01-05T10:00:00Z",
} as const;

export const caseDetail = {
  ...caseSummary,
  resolved_location_id: "DOCK-1",
  first_seen: "2026-01-05T08:15:00Z",
  last_seen: "2026-01-05T09:15:00Z",
  finalized_at: null,
  canonical_state_revision: 12,
  approval_ref: null,
  approver_role: "controller",
  reconciliation_required: false,
  last_plan_id: "0192f4c1-0000-7000-8000-0000000000b1",
  suppression_reason: null,
  zone_id: "ZONE-A",
  window_start: "2026-01-05T08:00:00Z",
  window_end: "2026-01-05T10:00:00Z",
  close_reason: null,
  evidence_version: 1,
  plan_revision_required: false,
  lot_id: "LOT-1",
} as const;

export const evidence = {
  version: 1,
  reason_code: "phantom_receipt",
  state_revision: 12,
  aggregate_version: 3,
  state_hash: "a".repeat(64),
  gtin: "01234567890123",
  location_id: "DOCK-1",
  lot_id: "LOT-1",
  qty: "12.000",
  deadline: "2026-01-05T09:15:00Z",
  provisional: true,
  detector: {
    family: "innate",
    calibrated_probability: "0.8",
    baseline_context: "run",
    shrinkage: "0",
    effective_sample: "0",
  },
} as const;

export const plan = {
  plan_id: "0192f4c1-0000-7000-8000-0000000000b1",
  run_id: runId,
  revision: 1,
  previous_plan_id: null,
  shift_key: "2026-01-05|day",
  shift_start: "2026-01-05T06:00:00Z",
  shift_end: "2026-01-05T18:00:00Z",
  policy_version: "policy.triage.v1",
  policy_hash: "b".repeat(64),
  plan_hash: "c".repeat(64),
  capacity: {
    controller_minutes: 180,
    qa_minutes: 60,
    audit_reserve_minutes: 36,
    controller_overrun_minutes: 0,
  },
  capacity_minutes: 180,
  created_at: "2026-01-05T16:15:00Z",
  selected: [
    {
      case_id: "0192f4c1-0000-7000-8000-0000000000c1",
      rank: 1,
      priority: "0.41",
      benefit_cents: 25000,
      adjusted_benefit_cents: 24000,
      minutes: 30,
      action: "L2_count",
      reason_code: "ranked",
      capacity_overrun: false,
      near_tie: false,
      expires_at: "2026-01-05T18:00:00Z",
    },
  ],
  deferred: [],
  suppressed: [],
} as const;

export const metrics = {
  run_id: runId,
  events_ingested: 10422,
  cases_open: 4,
  cases_closed: 27,
  audit_chain_ok: true,
  open_gaps: 0,
  dead_letter_depth: 0,
  watermark_age_seconds: 540,
  state_revision: 44,
} as const;

export const watermarks = {
  run_id: runId,
  global_watermark: "2026-01-05T09:45:00Z",
  tick_index: 120,
  sources: [
    {
      source_id: "wms.receiving",
      status: "HEALTHY",
      last_seen: "2026-01-05T10:00:00Z",
      watermark: "2026-01-05T09:45:00Z",
      event_count: 42,
      lag_seconds: 900,
    },
  ],
  gaps: [],
} as const;

export const approvals = {
  items: [
    {
      approval_id: "0192f4c1-0000-7000-8000-0000000000aa",
      case_id: caseSummary.case_id,
      action: "L3_quarantine",
      severity: "0.7",
      probability: "0.6",
      benefit_cents: 12000,
      approval_due_at: "2026-01-05T10:00:00Z",
    },
  ],
} as const;

export const alarms = { items: [] as const };
export const casePage = { items: [caseSummary], next_cursor: null };
export const evidencePage = { items: [evidence], next_cursor: null };
export const tasksPage = { items: [] as const };
export const planPage = { items: [plan], next_cursor: null };

export const learningReport = {
  run_id: runId,
  mode: "frozen",
  policy_version: "policy.learning.v1",
  config_hash: "d".repeat(64),
  fitness: [
    {
      family: "innate",
      artifact_id: "e".repeat(64),
      tp: 2,
      fp: 1,
      excluded: 0,
      fitness: "0.75",
      cost_fitness: "0.7",
    },
  ],
  memory: [],
  checkpoints: [],
  censoring: { open_cases: 1, censored: 0, labelled: 3 },
  audit: null,
} as const;

export const auditVerification = {
  run_id: runId,
  audit_chain_ok: true,
  audit_anchor_ok: true,
  anchor_status: "ok",
  head_hash: "f".repeat(64),
  latest_anchor: {
    anchor_seq: 42,
    head_hash: "f".repeat(64),
    anchored_at: "2026-01-05T10:00:00Z",
    sink: "file",
  },
  anchor_reason: null,
} as const;

export const auditPage = {
  items: [
    {
      seq: 1,
      run_id: runId,
      event_type: "case.opened",
      actor_role: "system",
      payload: {},
      prev_hash: "0".repeat(64),
      entry_hash: "1".repeat(64),
      occurred_at: "2026-01-05T08:00:00Z",
    },
  ],
  next_cursor: null,
} as const;

export const scenarios = {
  items: [
    {
      scenario_id: "demo_7day_a",
      run_id: runId,
      status: "idle",
      offset: 0,
      speed: 2016,
      elapsed_seconds: 0,
      started_at: null,
      updated_at: null,
      last_error: null,
      scenario: {
        name: "Demo 7-day profile A",
        seed: 42,
        days: 7,
        noise_profile: "A",
      },
    },
  ],
  next_cursor: null,
} as const;
