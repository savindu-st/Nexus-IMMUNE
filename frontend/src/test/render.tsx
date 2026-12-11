import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, type RenderResult } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";

import {
  SessionContext,
  type SessionContextValue,
} from "@/providers/session-provider";
import { ThemeProvider } from "@/providers/theme-provider";
import type { Session } from "@/lib/types";

export const SESSION: Session = {
  env: "demo",
  demo_mode: true,
  run_id: "run-a",
  csrf_token: "csrf-token",
  version: "2.0",
};

export function renderWithProviders(
  ui: ReactElement,
  {
    route = "/",
    session = SESSION,
    sessionState,
  }: {
    route?: string;
    session?: Session | null;
    sessionState?: Partial<SessionContextValue>;
  } = {},
): RenderResult {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } },
  });
  const value: SessionContextValue = {
    session,
    isLoading: false,
    error: null,
    refetch: vi.fn(),
    ...sessionState,
  };
  return render(
    <ThemeProvider>
      <QueryClientProvider client={queryClient}>
        <SessionContext.Provider value={value}>
          <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
        </SessionContext.Provider>
      </QueryClientProvider>
    </ThemeProvider>,
  );
}

export function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

export function mockFetch(
  handler: (url: URL, init?: RequestInit) => Response | Promise<Response>,
): ReturnType<typeof vi.fn> {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const raw = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    return handler(new URL(raw, "http://localhost"), init);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}
