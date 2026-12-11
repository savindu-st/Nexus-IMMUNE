import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { Route, Routes } from "react-router-dom";

import { AppShell } from "@/components/layout/app-shell";
import { renderWithProviders } from "@/test/render";

function shellRoutes() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<p>Queue child</p>} />
        <Route path="/audit" element={<p>Audit child</p>} />
      </Route>
    </Routes>
  );
}

describe("AppShell", () => {
  it("marks the active nav item and preserves the run", () => {
    renderWithProviders(shellRoutes(), { route: "/audit?run_id=run-a" });
    expect(screen.getByText("Audit child")).toBeInTheDocument();
    const links = screen.getAllByRole("link", { name: "Audit" });
    expect(links.length).toBeGreaterThan(0);
    expect(links.every((link) => link.getAttribute("aria-current") === "page")).toBe(true);
    expect(links[0]).toHaveAttribute("href", "/audit?run_id=run-a");
  });

  it("toggles the theme and announces the next theme", async () => {
    renderWithProviders(shellRoutes(), { route: "/audit?run_id=run-a" });
    const user = userEvent.setup();
    const toggles = screen.getAllByRole("button", { name: "Switch to light theme" });
    await user.click(toggles[0]);
    await waitFor(() => {
      expect(
        screen.getAllByRole("button", { name: "Switch to dark theme" }).length,
      ).toBeGreaterThan(0);
    });
  });

  it("keeps element ids unique across the shell", () => {
    renderWithProviders(shellRoutes(), { route: "/audit?run_id=run-a" });
    const ids = Array.from(document.querySelectorAll("[id]")).map((element) => element.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it("switches run through the sidebar form", async () => {
    renderWithProviders(shellRoutes(), { route: "/?run_id=run-a" });
    const user = userEvent.setup();
    const input = screen.getAllByLabelText("Run")[0];
    await user.clear(input);
    await user.type(input, "run-b");
    await user.click(screen.getAllByRole("button", { name: "Switch run" })[0]);
    expect(await screen.findByText("Queue child")).toBeInTheDocument();
  });
});
