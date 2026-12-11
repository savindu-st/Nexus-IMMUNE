import { screen } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { PlanPage } from "@/pages/plan-page";
import { plan } from "@/test/fixtures";
import { jsonResponse, mockFetch, renderWithProviders } from "@/test/render";

const PLAN_ID = "0192f4c1-0000-7000-8000-0000000000b1";

describe("PlanPage", () => {
  it("renders the capacity ledger and switches dispositions", async () => {
    mockFetch((url) => {
      if (url.pathname.endsWith(`/v1/plans/${PLAN_ID}`)) return jsonResponse(plan);
      return jsonResponse({ code: "NOT_FOUND", detail: "not mocked" }, 404);
    });
    const user = userEvent.setup();
    renderWithProviders(
      <Routes>
        <Route path="/plans/:planId" element={<PlanPage />} />
      </Routes>,
      { route: `/plans/${PLAN_ID}?run_id=run-a` },
    );

    expect(await screen.findByRole("heading", { name: "Plan 0192f4c1" })).toBeInTheDocument();
    expect(screen.getByText("Controller minutes")).toBeInTheDocument();
    expect(screen.getByRole("meter", { name: "Selected workload / controller capacity" })).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Selected items in this plan" })).toBeInTheDocument();

    const deferred = screen.getByRole("button", { name: /Deferred/ });
    await user.click(deferred);
    expect(deferred).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("No deferred items")).toBeInTheDocument();
  });
});
