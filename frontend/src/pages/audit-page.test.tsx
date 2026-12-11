import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { AuditPage } from "@/pages/audit-page";
import { auditPage, auditVerification, metrics } from "@/test/fixtures";
import { jsonResponse, mockFetch, renderWithProviders } from "@/test/render";

function routes(verification: unknown = auditVerification): (url: URL) => Response {
  return (url) => {
    if (url.pathname.endsWith("/audit/verify")) return jsonResponse(verification);
    if (url.pathname.endsWith("/audit")) return jsonResponse(auditPage);
    if (url.pathname.endsWith("/metrics")) return jsonResponse(metrics);
    return jsonResponse({ code: "NOT_FOUND", detail: "not mocked" }, 404);
  };
}

describe("AuditPage", () => {
  it("shows the verified hero, chain facts and entries", async () => {
    mockFetch(routes());
    renderWithProviders(<AuditPage />, { route: "/audit?run_id=run-a" });

    expect(await screen.findByText("Audit chain verified")).toBeInTheDocument();
    expect(screen.getByText("42")).toBeInTheDocument();
    expect(screen.getByText("file")).toBeInTheDocument();
    expect(screen.getByText("case.opened")).toBeInTheDocument();
  });

  it("turns a broken chain into an incident", async () => {
    mockFetch(
      routes({
        ...auditVerification,
        audit_chain_ok: false,
        audit_anchor_ok: null,
        anchor_status: "unverified",
      }),
    );
    renderWithProviders(<AuditPage />, { route: "/audit?run_id=run-a" });

    const alerts = await screen.findAllByRole("alert");
    expect(alerts.some((alert) => alert.textContent?.includes("Incident: audit chain broken"))).toBe(true);
    expect(screen.getByText("Do not serve more decisions")).toBeInTheDocument();
  });

  it("labels a missing anchor as pending, not as a chain failure", async () => {
    mockFetch(
      routes({
        ...auditVerification,
        audit_anchor_ok: null,
        anchor_status: "unverified",
        latest_anchor: null,
      }),
    );
    renderWithProviders(<AuditPage />, { route: "/audit?run_id=run-a" });

    expect(await screen.findByText("No audit anchor yet")).toBeInTheDocument();
    expect(screen.getByText("No anchor recorded yet.")).toBeInTheDocument();
  });
});
