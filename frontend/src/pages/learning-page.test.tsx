import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { LearningPage } from "@/pages/learning-page";
import { learningReport } from "@/test/fixtures";
import { jsonResponse, mockFetch, renderWithProviders } from "@/test/render";

function routes(report: unknown = learningReport): (url: URL) => Response {
  return (url) => {
    if (url.pathname.endsWith("/learning/report")) return jsonResponse(report);
    return jsonResponse({ code: "NOT_FOUND", detail: "not mocked" }, 404);
  };
}

describe("LearningPage", () => {
  it("renders fitness and the exploratory framing", async () => {
    mockFetch(routes());
    renderWithProviders(<LearningPage />, { route: "/learning?run_id=run-a" });

    expect(await screen.findByRole("heading", { name: "Learning and fitness" })).toBeInTheDocument();
    expect(screen.getByText("Exploratory")).toBeInTheDocument();
    expect(screen.getByText("The learning holdout remains sealed")).toBeInTheDocument();
    expect(screen.getByText("0.750")).toBeInTheDocument();
    expect(screen.getByText("No recurrence recorded.")).toBeInTheDocument();
    expect(screen.getByText("No checkpoint crossed yet.")).toBeInTheDocument();
    expect(screen.getByText("No audit shift selected.")).toBeInTheDocument();
  });

  it("shows the no-labels empty state", async () => {
    mockFetch(routes({ ...learningReport, fitness: [] }));
    renderWithProviders(<LearningPage />, { route: "/learning?run_id=run-a" });
    expect(await screen.findByText("No labels applied yet")).toBeInTheDocument();
    expect(screen.getByText("The plumbing is visible; this is not a learning-lift claim.")).toBeInTheDocument();
  });
});
