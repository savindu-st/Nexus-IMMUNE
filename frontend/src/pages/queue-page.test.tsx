import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { QueuePage } from "@/pages/queue-page";
import {
  alarms,
  approvals,
  casePage,
  metrics,
  planPage,
  watermarks,
} from "@/test/fixtures";
import { jsonResponse, mockFetch, renderWithProviders } from "@/test/render";

function queueRoutes(url: URL): Response {
  if (url.pathname.endsWith("/v1/cases")) return jsonResponse(casePage);
  if (url.pathname.endsWith("/metrics")) return jsonResponse(metrics);
  if (url.pathname.endsWith("/approvals")) return jsonResponse(approvals);
  if (url.pathname.endsWith("/watermarks")) return jsonResponse(watermarks);
  if (url.pathname.endsWith("/v1/plans")) return jsonResponse(planPage);
  if (url.pathname.endsWith("/alarms")) return jsonResponse(alarms);
  return jsonResponse({ code: "NOT_FOUND", detail: "not mocked" }, 404);
}

describe("QueuePage", () => {
  it("renders KPIs, cases, approvals and source health", async () => {
    mockFetch((url) => queueRoutes(url));
    renderWithProviders(<QueuePage />, { route: "/?run_id=run-a" });

    expect(await screen.findByRole("heading", { name: "Case queue" })).toBeInTheDocument();
    expect(await screen.findByRole("table", { name: "Case queue for the selected run" })).toBeInTheDocument();
    expect(screen.getAllByText("0192f4c1").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Phantom receipt").length).toBeGreaterThan(0);
    expect(screen.getByText("10,422")).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Pending approvals" })).toBeInTheDocument();
    expect(await screen.findByText("wms.receiving")).toBeInTheDocument();
    expect(screen.getAllByText("Open").length).toBeGreaterThan(0);
  });

  it("keeps the case list visible when metrics are degraded", async () => {
    mockFetch((url) => {
      if (url.pathname.endsWith("/metrics")) {
        return jsonResponse({ code: "UPSTREAM", detail: "metrics failed" }, 500);
      }
      return queueRoutes(url);
    });
    renderWithProviders(<QueuePage />, { route: "/?run_id=run-a" });

    expect((await screen.findAllByText("0192f4c1")).length).toBeGreaterThan(0);
    expect((await screen.findAllByText(/Run metrics unavailable/)).length).toBeGreaterThan(0);
  });

  it("shows a useful empty state in demo mode", async () => {
    mockFetch((url) => {
      if (url.pathname.endsWith("/v1/cases")) {
        return jsonResponse({ items: [], next_cursor: null });
      }
      return queueRoutes(url);
    });
    renderWithProviders(<QueuePage />, { route: "/?run_id=run-a" });

    expect(await screen.findByText("No cases yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open scenarios" })).toHaveAttribute(
      "href",
      "/scenarios?run_id=run-a",
    );
  });

  it("applies a status filter through the URL and refetches", async () => {
    const fetchMock = mockFetch((url) => queueRoutes(url));
    const user = userEvent.setup();
    renderWithProviders(<QueuePage />, { route: "/?run_id=run-a" });

    await screen.findAllByText("0192f4c1");
    await user.selectOptions(screen.getByLabelText("Status"), "AWAITING_APPROVAL");
    await user.click(screen.getByRole("button", { name: "Apply filters" }));

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([input]) => String(input).includes("status=AWAITING_APPROVAL")),
      ).toBe(true);
    });
  });
});
