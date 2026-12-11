import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { ScenariosPage } from "@/pages/scenarios-page";
import { scenarios } from "@/test/fixtures";
import { jsonResponse, mockFetch, renderWithProviders } from "@/test/render";

function route(url: URL): Response {
  if (url.pathname.endsWith("/v1/demo/scenarios")) return jsonResponse(scenarios);
  if (url.pathname.includes("/v1/demo/scenarios/demo_7day_a/")) {
    return jsonResponse({ ...scenarios.items[0], status: "running" }, 200);
  }
  return jsonResponse({ code: "NOT_FOUND", detail: "not mocked" }, 404);
}

describe("ScenariosPage", () => {
  it("posts start with the CSRF header and idempotency key", async () => {
    const fetchMock = mockFetch((url) => route(url));
    const user = userEvent.setup();
    renderWithProviders(<ScenariosPage />, { route: "/scenarios?run_id=run-a" });

    expect(await screen.findByRole("heading", { name: "Demo scenarios" })).toBeInTheDocument();
    expect(screen.getByText("Demo 7-day profile A")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Start" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).includes("/demo_7day_a/start") &&
          (init as RequestInit | undefined)?.method === "POST",
      );
      expect(call).toBeTruthy();
      const headers = new Headers((call?.[1] as RequestInit | undefined)?.headers);
      expect(headers.get("X-Immune-CSRF")).toBe("csrf-token");
      expect(headers.get("Idempotency-Key")).toBeTruthy();
    });
  });

  it("keeps reset behind a disclosure and posts reset only after opening it", async () => {
    const fetchMock = mockFetch((url) => route(url));
    const user = userEvent.setup();
    renderWithProviders(<ScenariosPage />, { route: "/scenarios?run_id=run-a" });

    await screen.findByText("Demo 7-day profile A");
    const summary = screen.getByText("Reset (starts a new run)…");
    const details = summary.closest("details");
    expect(details).not.toHaveAttribute("open");
    await user.click(summary);
    expect(details).toHaveAttribute("open");
    await user.click(screen.getByRole("button", { name: "Reset scenario" }));

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([input]) => String(input).includes("/demo_7day_a/reset")),
      ).toBe(true);
    });
  });

  it("returns not found outside demo mode", () => {
    mockFetch((url) => route(url));
    renderWithProviders(<ScenariosPage />, {
      route: "/scenarios",
      session: { env: "pilot", demo_mode: false, run_id: "run-a", csrf_token: "csrf" },
    });
    expect(screen.getByText("Not found")).toBeInTheDocument();
  });
});
