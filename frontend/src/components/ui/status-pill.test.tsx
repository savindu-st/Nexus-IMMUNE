import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import {
  BasisPill,
  CaseStatusPill,
  ScenarioStatusPill,
  SourceStatusPill,
} from "@/components/ui/status-pill";

describe("status pills", () => {
  it("renders a case status with text and a decorative icon", () => {
    render(<CaseStatusPill status="AWAITING_APPROVAL" />);
    expect(screen.getByText("Awaiting approval")).toBeInTheDocument();
    const icon = document.querySelector('span[aria-hidden="true"]');
    expect(icon).toBeInTheDocument();
  });

  it("renders basis, source and scenario states without colour-only meaning", () => {
    render(<BasisPill provisional />);
    expect(screen.getByText("Provisional")).toBeInTheDocument();

    render(<SourceStatusPill status="DATA_GAP" />);
    expect(screen.getByText("Data gap")).toBeInTheDocument();

    render(<ScenarioStatusPill status="paused" />);
    expect(screen.getByText("Paused")).toBeInTheDocument();
  });
});
