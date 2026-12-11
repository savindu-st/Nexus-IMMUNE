const UTC_TIME = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});

const RELATIVE = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
const NUMBER = new Intl.NumberFormat("en-US");

export function isPresent<T>(value: T | null | undefined): value is T {
  return value !== null && value !== undefined && value !== "";
}

export function formatTime(value: string | null | undefined): string {
  if (!isPresent(value)) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  const parts = Object.fromEntries(
    UTC_TIME.formatToParts(date)
      .filter((part) => part.type !== "literal")
      .map((part) => [part.type, part.value]),
  );
  return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}:${parts.second} UTC`;
}

export function formatDate(value: string | null | undefined): string {
  const formatted = formatTime(value);
  return formatted === "—" ? formatted : formatted.slice(0, 10);
}

function relativeParts(seconds: number): [number, Intl.RelativeTimeFormatUnit] {
  const abs = Math.abs(seconds);
  if (abs < 60) return [Math.round(seconds), "second"];
  if (abs < 3_600) return [Math.round(seconds / 60), "minute"];
  if (abs < 86_400) return [Math.round(seconds / 3_600), "hour"];
  return [Math.round(seconds / 86_400), "day"];
}

export function formatAge(value: string | null | undefined, now = Date.now()): string {
  if (!isPresent(value)) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  const [amount, unit] = relativeParts((date.getTime() - now) / 1_000);
  return RELATIVE.format(amount, unit);
}

export function formatDuration(seconds: number | null | undefined): string {
  if (!isPresent(seconds) || !Number.isFinite(seconds)) return "—";
  const value = Math.max(0, Math.round(seconds));
  if (value < 60) return `${value}s`;
  if (value < 3_600) return `${Math.floor(value / 60)}m`;
  if (value < 86_400) {
    const hours = Math.floor(value / 3_600);
    const minutes = Math.floor((value % 3_600) / 60);
    return minutes ? `${hours}h ${minutes}m` : `${hours}h`;
  }
  const days = Math.floor(value / 86_400);
  const hours = Math.floor((value % 86_400) / 3_600);
  return hours ? `${days}d ${hours}h` : `${days}d`;
}

export function formatSimulatedTime(seconds: number | null | undefined): string {
  return formatDuration(seconds);
}

export function formatNumber(value: number | null | undefined): string {
  if (!isPresent(value) || !Number.isFinite(value)) return "—";
  return NUMBER.format(value);
}

export function formatCents(value: number | null | undefined): string {
  if (!isPresent(value) || !Number.isFinite(value)) return "—";
  return `${NUMBER.format(value)} ¢`;
}

export function formatPercent(
  value: string | number | null | undefined,
  digits = 0,
): string {
  const parsed = parseNumber(value);
  return parsed === null ? "—" : `${(parsed * 100).toFixed(digits)}%`;
}

export function parseNumber(value: string | number | null | undefined): number | null {
  if (!isPresent(value)) return null;
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

export function formatProbability(value: string | number | null | undefined): string {
  const parsed = parseNumber(value);
  return parsed === null ? "—" : parsed.toFixed(3);
}

export function formatDecimal(
  value: string | number | null | undefined,
  digits = 3,
): string {
  const parsed = parseNumber(value);
  return parsed === null ? "—" : parsed.toFixed(digits);
}

export function shortHash(value: string | null | undefined, length = 12): string {
  if (!isPresent(value)) return "—";
  return value.length > length ? `${value.slice(0, length)}…` : value;
}

export function severityLevel(value: string | number | null | undefined): number {
  const parsed = parseNumber(value);
  if (parsed === null) return 0;
  return Math.max(0, Math.min(5, Math.round(parsed * 5)));
}

const STATUS_LABELS: Record<string, string> = {
  OPEN: "Open",
  TRIAGED: "Triaged",
  AWAITING_APPROVAL: "Awaiting approval",
  ACTIONED: "Actioned",
  CLOSED_CONFIRMED: "Closed — confirmed",
  CLOSED_REJECTED: "Closed — rejected",
  SUPERSEDED: "Superseded",
  EXPIRED: "Expired",
};

const ACTION_LABELS: Record<string, string> = {
  L1_observe: "L1 · Observe",
  L2_count: "L2 · Count",
  L3_quarantine: "L3 · Quarantine",
  L4_freeze: "L4 · Freeze",
};

const REASON_LABELS: Record<string, string> = {
  ranked: "Ranked",
  guardrail: "Guardrail",
  aging: "Aging",
  capacity: "Capacity",
  suppressed: "Suppressed",
  cooldown: "Cooldown",
  provisional: "Provisional",
  no_action: "No action",
  data_gap: "Data gap",
  policy: "Policy",
  duplicate: "Duplicate",
};

const SOURCE_LABELS: Record<string, string> = {
  UNKNOWN: "Unknown",
  HEALTHY: "Healthy",
  SLOW: "Slow",
  DATA_GAP: "Data gap",
};

const SCENARIO_LABELS: Record<string, string> = {
  idle: "Idle",
  running: "Running",
  paused: "Paused",
  completed: "Completed",
  failed: "Failed",
};

export function humanize(value: string | null | undefined): string {
  if (!isPresent(value)) return "—";
  const spaced = value.replaceAll("_", " ").toLowerCase();
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

export function statusLabel(value: string | null | undefined): string {
  if (!isPresent(value)) return "—";
  return STATUS_LABELS[value] ?? humanize(value);
}

export function actionLabel(value: string | null | undefined): string {
  if (!isPresent(value)) return "—";
  return ACTION_LABELS[value] ?? humanize(value);
}

export function reasonLabel(value: string | null | undefined): string {
  if (!isPresent(value)) return "—";
  return REASON_LABELS[value] ?? humanize(value);
}

export function sourceStatusLabel(value: string | null | undefined): string {
  if (!isPresent(value)) return "—";
  return SOURCE_LABELS[value] ?? humanize(value);
}

export function scenarioStatusLabel(value: string | null | undefined): string {
  if (!isPresent(value)) return "—";
  return SCENARIO_LABELS[value] ?? humanize(value);
}

export function executionLabel(value: string | null | undefined): string {
  if (!isPresent(value)) return "—";
  if (value === "shadow") return "Shadow";
  if (value === "assisted") return "Assisted";
  return humanize(value);
}

export function dispositionLabel(value: string): string {
  if (value === "selected") return "Selected";
  if (value === "deferred") return "Deferred";
  return "Suppressed";
}

export function isOverdue(value: string | null | undefined, now = Date.now()): boolean {
  if (!isPresent(value)) return false;
  const date = new Date(value);
  return !Number.isNaN(date.getTime()) && date.getTime() < now;
}

export function isDueSoon(value: string | null | undefined, now = Date.now()): boolean {
  if (!isPresent(value)) return false;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return false;
  const delta = date.getTime() - now;
  return delta >= 0 && delta <= 30 * 60 * 1_000;
}

export function formatSpeed(value: number | null | undefined): string {
  if (!isPresent(value) || !Number.isFinite(value)) return "—";
  return `${NUMBER.format(Math.round(value))}×`;
}

export function titleCase(value: string): string {
  return value.charAt(0).toUpperCase() + value.slice(1);
}
