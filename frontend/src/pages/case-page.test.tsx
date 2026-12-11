import { screen } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { CasePage } from "@/pages/case-page";
import { auditPage, caseDetail, evidencePage, plan, tasksPage } from "@/test/fixtures";
import { jsonResponse, mockFetch, renderWithProviders } from "@/test/render";

const CASE_ID = "0192f4c1-0000-7000-8000-0000000000c1";
const PLAN_ID = "0192f4c1-0000-7000-8000-0000000000b1";

function routes(detail: unknown = caseDetail): (url: URL) => Response {
  return (url) => {
    if (url.pathname.endsWith(`/v1/cases/${CASE_ID}`)) return jsonResponse(detail);
    if (url.pathname.endsWith(`/v1/cases/${CASE_ID}/evidence`)) return jsonResponse(evidencePage);
    if (url.pathname.endsWith(`/v1/cases/${CASE_ID}/tasks`)) return jsonResponse(tasksPage);
    if (url.pathname.endsWith(`/v1/plans/${PLAN_ID}`)) return jsonResponse(plan);
    if (url.pathname.endsWith("/audit")) return jsonResponse(auditPage);
    if (url.pathname.endsWith("/metrics")) return jsonResponse({});
    return jsonResponse({ code: "NOT_FOUND", detail: "not mocked" }, 404);
  };
}

describe("CasePage", () => {
  it("renders decision, evidence, provenance, plan and activity", async () => {
    mockFetch(routes());
    renderWithProviders(
      <Routes>
        <Route path="/cases/:caseId" element={<CasePage />} />
      </Routes>,
      { route: `/cases/${CASE_ID}?run_id=run-a` },
    );

    expect(await screen.findByRole("heading", { name: "Case 0192f4c1" })).toBeInTheDocument();
    expect(screen.getAllByText("Phantom receipt").length).toBeGreaterThan(0);
    expect(screen.getByText("phantom_receipt")).toBeInTheDocument();
    expect(screen.getByText("Provenance and hashes")).toBeInTheDocument();
    expect(screen.getAllByText(/0\.800/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/innate/).length).toBeGreaterThan(0);
    expect(await screen.findByText("Revision 1 · 2026-01-05|day")).toBeInTheDocument();
    expect(screen.getAllByText("Open plan").length).toBeGreaterThan(0);
    expect(screen.getByText("case.opened")).toBeInTheDocument();
  });

  it("shows the reconciliation incident banner", async () => {
    mockFetch(routes({ ...caseDetail, reconciliation_required: true }));
    renderWithProviders(
      <Routes>
        <Route path="/cases/:caseId" element={<CasePage />} />
      </Routes>,
      { route: `/cases/${CASE_ID}?run_id=run-a` },
    );
    expect(await screen.findByText("Reconciliation required")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Reconciliation required");
  });

  it("renders hostile values as text, never as HTML", async () => {
    mockFetch(routes({ ...caseDetail, primary_archetype: "<script>alert(1)</script>" }));
    renderWithProviders(
      <Routes>
        <Route path="/cases/:caseId" element={<CasePage />} />
      </Routes>,
      { route: `/cases/${CASE_ID}?run_id=run-a` },
    );
    expect(await screen.findByText("<script>alert(1)</script>")).toBeInTheDocument();
    expect(document.querySelector("script")).toBeNull();
  });
});
