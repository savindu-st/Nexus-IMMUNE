import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import { buildQuery, newIdempotencyKey, request } from "./api";
import type {
  ActionPlan,
  AlarmPage,
  ApprovalQueuePage,
  AuditPage,
  AuditVerification,
  CaseDetail,
  CasePage,
  CaseTaskPage,
  EvidencePage,
  LearningReport,
  PlanPage,
  QueueFilters,
  RunMetrics,
  ScenarioAction,
  ScenarioList,
  ScenarioState,
  Session,
  WatermarkSnapshot,
} from "./types";

const PAGE_SIZE = 20;

export const queryKeys = {
  session: ["session"] as const,
  cases: (runId: string, filters: QueueFilters) =>
    ["cases", runId, filters.status ?? "", filters.archetype_family ?? "", filters.cursor ?? ""] as const,
  case: (caseId: string) => ["case", caseId] as const,
  evidence: (caseId: string) => ["evidence", caseId] as const,
  tasks: (caseId: string) => ["tasks", caseId] as const,
  plans: (runId: string, cursor?: string) => ["plans", runId, cursor ?? ""] as const,
  plan: (planId: string) => ["plan", planId] as const,
  approvals: (runId: string) => ["approvals", runId] as const,
  alarms: (runId: string) => ["alarms", runId] as const,
  watermarks: (runId: string) => ["watermarks", runId] as const,
  metrics: (runId: string) => ["metrics", runId] as const,
  audit: (runId: string) => ["audit", runId] as const,
  auditVerify: (runId: string) => ["audit-verify", runId] as const,
  learning: (runId: string) => ["learning", runId] as const,
  scenarios: ["scenarios"] as const,
};

function signalOf(signal: AbortSignal | undefined): RequestInit {
  return signal ? { signal } : {};
}

export function useSession() {
  return useQuery({
    queryKey: queryKeys.session,
    queryFn: ({ signal }) => request<Session>("/session", signalOf(signal)),
    staleTime: Number.POSITIVE_INFINITY,
    retry: 1,
  });
}

export function useCases(runId: string, filters: QueueFilters) {
  return useQuery({
    queryKey: queryKeys.cases(runId, filters),
    queryFn: ({ signal }) =>
      request<CasePage>(
        `/v1/cases${buildQuery({
          run_id: runId,
          status: filters.status,
          archetype_family: filters.archetype_family,
          cursor: filters.cursor,
          limit: PAGE_SIZE,
        })}`,
        signalOf(signal),
      ),
    placeholderData: keepPreviousData,
    enabled: runId.length > 0,
  });
}

export function useCase(caseId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.case(caseId ?? ""),
    queryFn: ({ signal }) => request<CaseDetail>(`/v1/cases/${encodeURIComponent(caseId ?? "")}`, signalOf(signal)),
    enabled: Boolean(caseId),
  });
}

export function useEvidence(caseId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.evidence(caseId ?? ""),
    queryFn: ({ signal }) =>
      request<EvidencePage>(
        `/v1/cases/${encodeURIComponent(caseId ?? "")}/evidence${buildQuery({ limit: 100 })}`,
        signalOf(signal),
      ),
    enabled: Boolean(caseId),
  });
}

export function useTasks(caseId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.tasks(caseId ?? ""),
    queryFn: ({ signal }) =>
      request<CaseTaskPage>(`/v1/cases/${encodeURIComponent(caseId ?? "")}/tasks`, signalOf(signal)),
    enabled: Boolean(caseId),
  });
}

export function usePlans(runId: string, cursor?: string) {
  return useQuery({
    queryKey: queryKeys.plans(runId, cursor),
    queryFn: ({ signal }) =>
      request<PlanPage>(
        `/v1/plans${buildQuery({ run_id: runId, cursor, limit: PAGE_SIZE })}`,
        signalOf(signal),
      ),
    placeholderData: keepPreviousData,
    enabled: runId.length > 0,
  });
}

export function useQueuePlans(runId: string) {
  return useQuery({
    queryKey: [...queryKeys.plans(runId, undefined), "queue"] as const,
    queryFn: ({ signal }) =>
      request<PlanPage>(`/v1/plans${buildQuery({ run_id: runId, limit: 5 })}`, signalOf(signal)),
    enabled: runId.length > 0,
  });
}

export function usePlan(planId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: queryKeys.plan(planId ?? ""),
    queryFn: ({ signal }) =>
      request<ActionPlan>(`/v1/plans/${encodeURIComponent(planId ?? "")}`, signalOf(signal)),
    enabled: Boolean(planId) && enabled,
  });
}

export function useApprovals(runId: string) {
  return useQuery({
    queryKey: queryKeys.approvals(runId),
    queryFn: ({ signal }) =>
      request<ApprovalQueuePage>(
        `/v1/runs/${encodeURIComponent(runId)}/approvals${buildQuery({ limit: 100 })}`,
        signalOf(signal),
      ),
    enabled: runId.length > 0,
  });
}

export function useAlarms(runId: string) {
  return useQuery({
    queryKey: queryKeys.alarms(runId),
    queryFn: ({ signal }) =>
      request<AlarmPage>(
        `/v1/runs/${encodeURIComponent(runId)}/alarms${buildQuery({ limit: 100 })}`,
        signalOf(signal),
      ),
    enabled: runId.length > 0,
  });
}

export function useWatermarks(runId: string) {
  return useQuery({
    queryKey: queryKeys.watermarks(runId),
    queryFn: ({ signal }) =>
      request<WatermarkSnapshot>(
        `/v1/runs/${encodeURIComponent(runId)}/watermarks`,
        signalOf(signal),
      ),
    enabled: runId.length > 0,
  });
}

export function useMetrics(runId: string) {
  return useQuery({
    queryKey: queryKeys.metrics(runId),
    queryFn: ({ signal }) =>
      request<RunMetrics>(`/v1/runs/${encodeURIComponent(runId)}/metrics`, signalOf(signal)),
    enabled: runId.length > 0,
  });
}

export function useAuditEntries(runId: string) {
  return useQuery({
    queryKey: queryKeys.audit(runId),
    queryFn: ({ signal }) =>
      request<AuditPage>(
        `/v1/runs/${encodeURIComponent(runId)}/audit${buildQuery({ limit: 50 })}`,
        signalOf(signal),
      ),
    enabled: runId.length > 0,
  });
}

export function useAuditVerification(runId: string) {
  return useQuery({
    queryKey: queryKeys.auditVerify(runId),
    queryFn: ({ signal }) =>
      request<AuditVerification>(
        `/v1/runs/${encodeURIComponent(runId)}/audit/verify`,
        signalOf(signal),
      ),
    enabled: runId.length > 0,
  });
}

export function useLearning(runId: string) {
  return useQuery({
    queryKey: queryKeys.learning(runId),
    queryFn: ({ signal }) =>
      request<LearningReport>(
        `/v1/runs/${encodeURIComponent(runId)}/learning/report`,
        signalOf(signal),
      ),
    enabled: runId.length > 0,
  });
}

export function useScenarios(enabled = true) {
  return useQuery({
    queryKey: queryKeys.scenarios,
    queryFn: ({ signal }) => request<ScenarioList>("/v1/demo/scenarios", signalOf(signal)),
    enabled,
  });
}

export function useScenarioAction() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({
      scenarioId,
      action,
      csrf,
    }: {
      scenarioId: string;
      action: ScenarioAction;
      csrf: string;
    }) => {
      const body =
        action === "start" || action === "reset" ? JSON.stringify({ speed: 2016 }) : undefined;
      return request<ScenarioState>(`/v1/demo/scenarios/${encodeURIComponent(scenarioId)}/${action}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Immune-CSRF": csrf,
          "Idempotency-Key": newIdempotencyKey(),
        },
        body,
      });
    },
    onSuccess: () => {
      void queryClient.invalidateQueries();
    },
  });
}
