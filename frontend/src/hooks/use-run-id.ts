import { useEffect } from "react";
import { useSearchParams } from "react-router-dom";

import { useSessionContext } from "@/providers/session-provider";

export function useRunId(): string {
  const { session } = useSessionContext();
  const [params] = useSearchParams();
  return params.get("run_id") || session?.run_id || "";
}

export function withRun(path: string, runId: string): string {
  if (!runId) return path;
  const separator = path.includes("?") ? "&" : "?";
  return `${path}${separator}run_id=${encodeURIComponent(runId)}`;
}

export function usePageTitle(title: string): void {
  useEffect(() => {
    document.title = `${title} — IMMUNE`;
  }, [title]);
}

export function useSyncRunId(runId: string | null | undefined): void {
  const [params, setParams] = useSearchParams();
  useEffect(() => {
    if (!runId || params.get("run_id") === runId) return;
    const next = new URLSearchParams(params);
    next.set("run_id", runId);
    setParams(next, { replace: true });
  }, [runId, params, setParams]);
}

export function pageTitleFromRun(runId: string): string {
  return runId ? `Run ${runId}` : "Operator console";
}
