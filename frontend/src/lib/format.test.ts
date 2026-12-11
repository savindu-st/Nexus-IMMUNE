import { describe, expect, it } from "vitest";

import {
  actionLabel,
  executionLabel,
  formatAge,
  formatCents,
  formatDecimal,
  formatPercent,
  formatProbability,
  formatTime,
  humanize,
  isDueSoon,
  isOverdue,
  reasonLabel,
  severityLevel,
  shortHash,
  statusLabel,
} from "@/lib/format";

describe("format helpers", () => {
  it("formats UTC timestamps and handles invalid values", () => {
    expect(formatTime("2026-01-05T09:15:00Z")).toBe("2026-01-05 09:15:00 UTC");
    expect(formatTime(null)).toBe("—");
    expect(formatTime("not-a-date")).toBe("not-a-date");
  });

  it("formats relative ages from an injected clock", () => {
    const now = Date.parse("2026-01-05T10:00:00Z");
    expect(formatAge("2026-01-05T09:48:00Z", now)).toBe("12 minutes ago");
    expect(formatAge("2026-01-05T11:00:00Z", now)).toBe("in 1 hour");
    expect(formatAge(null, now)).toBe("—");
  });

  it("formats cents, probabilities and percentages", () => {
    expect(formatCents(1234)).toBe("1,234 ¢");
    expect(formatCents(null)).toBe("—");
    expect(formatProbability("0.8")).toBe("0.800");
    expect(formatProbability(null)).toBe("—");
    expect(formatPercent(0.25)).toBe("25%");
    expect(formatDecimal("0.12345", 2)).toBe("0.12");
  });

  it("maps machine labels and falls back safely", () => {
    expect(statusLabel("AWAITING_APPROVAL")).toBe("Awaiting approval");
    expect(actionLabel("L3_quarantine")).toBe("L3 · Quarantine");
    expect(reasonLabel("data_gap")).toBe("Data gap");
    expect(executionLabel("shadow")).toBe("Shadow");
    expect(humanize("cold_chain")).toBe("Cold chain");
    expect(statusLabel("NEW_VALUE")).toBe("New value");
    expect(statusLabel(null)).toBe("—");
  });

  it("buckets severity and truncates hashes", () => {
    expect(severityLevel("0")).toBe(0);
    expect(severityLevel("0.2")).toBe(1);
    expect(severityLevel("0.82")).toBe(4);
    expect(severityLevel("1")).toBe(5);
    expect(severityLevel(null)).toBe(0);
    expect(shortHash("a".repeat(64))).toBe(`${"a".repeat(12)}…`);
    expect(shortHash("short")).toBe("short");
    expect(shortHash(null)).toBe("—");
  });

  it("detects overdue and due-soon timestamps", () => {
    const now = Date.parse("2026-01-05T10:00:00Z");
    expect(isOverdue("2026-01-05T09:59:00Z", now)).toBe(true);
    expect(isOverdue("2026-01-05T10:01:00Z", now)).toBe(false);
    expect(isDueSoon("2026-01-05T10:10:00Z", now)).toBe(true);
    expect(isDueSoon("2026-01-05T11:10:00Z", now)).toBe(false);
  });
});
