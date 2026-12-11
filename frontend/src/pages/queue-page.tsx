import {
  ArrowLeft,
  ArrowRight,
  Clock,
  Database,
  Funnel,
  FolderOpen,
  ShieldCheck,
  Stack,
  Warning,
  X,
} from "@phosphor-icons/react";
import { useMemo, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { Banner } from "@/components/ui/banner";
import { Button, buttonStyles } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle, StatCard } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState, SectionError } from "@/components/ui/error-state";
import { TableSkeleton } from "@/components/ui/loading";
import { PageHeader, Section } from "@/components/ui/page-header";
import { BasisPill, CaseStatusPill, Pill, SourceStatusPill } from "@/components/ui/status-pill";
import { SeverityBar } from "@/components/ui/severity";
import { Table, TableWrap, TBody, Td, Th, THead } from "@/components/ui/table";
import { RelativeTime, Timestamp } from "@/components/ui/time";
import { Legend } from "@/components/ui/legend";
import {
  actionLabel,
  executionLabel,
  formatCents,
  formatDuration,
  formatNumber,
  formatProbability,
  humanize,
  isDueSoon,
  isOverdue,
  shortHash,
  statusLabel,
} from "@/lib/format";
import {
  useAlarms,
  useApprovals,
  useCases,
  useMetrics,
  useQueuePlans,
  useWatermarks,
} from "@/lib/queries";
import type { CaseSummary, QueueFilters } from "@/lib/types";
import { usePageTitle, useRunId, withRun } from "@/hooks/use-run-id";
import { useSessionContext } from "@/providers/session-provider";

const STATUS_OPTIONS = [
  "OPEN",
  "TRIAGED",
  "AWAITING_APPROVAL",
  "ACTIONED",
  "CLOSED_CONFIRMED",
  "CLOSED_REJECTED",
  "SUPERSEDED",
  "EXPIRED",
];

function DueCell({ value }: { value: string | null | undefined }) {
  if (!value) return <span className="text-muted">—</span>;
  const overdue = isOverdue(value);
  const soon = isDueSoon(value);
  return (
    <div className="flex flex-col gap-0.5">
      <RelativeTime value={value} className={overdue ? "text-danger" : soon ? "text-warning" : ""} />
      <Timestamp value={value} className="text-[11px] text-muted" />
    </div>
  );
}

function QueueKpis({
  metrics,
  metricsError,
  onRetry,
  approvalCount,
  gapCount,
  watermarkAge,
}: {
  metrics: ReturnType<typeof useMetrics>["data"];
  metricsError: unknown;
  onRetry: () => void;
  approvalCount: number | null;
  gapCount: number | null;
  watermarkAge: number | null | undefined;
}) {
  return (
    <div className="space-y-3">
      {metricsError ? (
        <SectionError section="Run metrics" error={metricsError} onRetry={onRetry} />
      ) : null}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-6">
        <StatCard
          label="Open cases"
          value={formatNumber(metrics?.cases_open)}
          hint={metrics ? `${formatNumber(metrics.cases_closed)} closed` : "Run metrics unavailable"}
          icon={<FolderOpen size={18} aria-hidden="true" />}
          tone="info"
        />
        <StatCard
          label="Awaiting approval"
          value={approvalCount === null ? "—" : formatNumber(approvalCount)}
          hint="Read-only; approvals stay in the API"
          icon={<Clock size={18} aria-hidden="true" />}
          tone={approvalCount ? "warning" : "neutral"}
        />
        <StatCard
          label="Source gaps"
          value={gapCount === null ? "—" : formatNumber(gapCount)}
          hint={gapCount ? "Source health needs attention" : "No open gaps"}
          icon={<Database size={18} aria-hidden="true" />}
          tone={gapCount ? "warning" : "neutral"}
        />
        <StatCard
          label="Dead letters"
          value={formatNumber(metrics?.dead_letter_depth)}
          hint="Failed events awaiting replay"
          icon={<Warning size={18} aria-hidden="true" />}
          tone={metrics?.dead_letter_depth ? "danger" : "neutral"}
        />
        <StatCard
          label="Events ingested"
          value={formatNumber(metrics?.events_ingested)}
          hint={metrics ? `state rev ${formatNumber(metrics.state_revision)}` : "Run metrics unavailable"}
          icon={<Stack size={18} aria-hidden="true" />}
          tone="neutral"
        />
        <StatCard
          label="Watermark age"
          value={watermarkAge === null || watermarkAge === undefined ? "—" : formatDuration(watermarkAge)}
          hint="Lag behind the live stream"
          icon={<ActivityIcon />}
          tone={watermarkAge && watermarkAge > 900 ? "warning" : "neutral"}
        />
      </div>
    </div>
  );
}

function ActivityIcon() {
  return <Clock size={18} aria-hidden="true" />;
}

function CaseTable({ cases }: { cases: CaseSummary[] }) {
  return (
    <TableWrap label="Case queue">
      <Table caption="Case queue for the selected run">
        <THead>
          <tr>
            <Th>Case</Th>
            <Th>Status</Th>
            <Th>Basis</Th>
            <Th>Action</Th>
            <Th>Age</Th>
            <Th>Approval due</Th>
          </tr>
        </THead>
        <TBody>
          {cases.map((item) => (
            <tr key={item.case_id} className="group hover:bg-raised/50 focus-within:bg-raised/50">
              <Td>
                <div className="flex min-w-[230px] flex-col gap-1">
                  <div className="flex items-center gap-2">
                    <SeverityBar value={item.severity} />
                    <Link
                      to={`/cases/${item.case_id}`}
                      className="font-mono text-xs font-medium text-accent underline-offset-2 hover:underline"
                    >
                      {item.case_id.slice(0, 8)}
                    </Link>
                  </div>
                  <span className="text-xs text-muted">{humanize(item.primary_archetype)}</span>
                  {item.episode_count && item.episode_count > 1 ? (
                    <span className="text-[11px] text-muted">{item.episode_count} episodes</span>
                  ) : null}
                </div>
              </Td>
              <Td>
                <CaseStatusPill status={item.status} />
              </Td>
              <Td>
                <BasisPill provisional={item.provisional_basis} />
              </Td>
              <Td>
                <div className="flex flex-col gap-0.5">
                  <span className="text-xs font-medium text-foreground">{actionLabel(item.action)}</span>
                  <span className="text-[11px] text-muted">{executionLabel(item.execution_mode)}</span>
                </div>
              </Td>
              <Td>
                <RelativeTime value={item.created_at} className="text-xs text-muted" />
              </Td>
              <Td>
                <DueCell value={item.approval_due_at} />
              </Td>
            </tr>
          ))}
        </TBody>
      </Table>
    </TableWrap>
  );
}

function MobileCaseList({ cases }: { cases: CaseSummary[] }) {
  return (
    <div className="grid gap-3 md:hidden">
      {cases.map((item) => (
        <Link
          key={item.case_id}
          to={`/cases/${item.case_id}`}
          className="rounded-lg border border-border bg-surface p-4 transition-colors hover:border-border-strong"
          aria-label={`Open case ${item.case_id.slice(0, 8)}`}
        >
          <div className="flex items-start justify-between gap-3">
            <SeverityBar value={item.severity} />
            <CaseStatusPill status={item.status} />
          </div>
          <p className="mt-2 font-mono text-xs text-accent">{item.case_id.slice(0, 8)}</p>
          <p className="mt-0.5 text-sm text-foreground">{humanize(item.primary_archetype)}</p>
          <dl className="mt-3 grid grid-cols-2 gap-2 text-xs">
            <div>
              <dt className="text-muted">Action</dt>
              <dd className="text-foreground">{actionLabel(item.action)}</dd>
            </div>
            <div>
              <dt className="text-muted">Basis</dt>
              <dd className="text-foreground">{item.provisional_basis ? "Provisional" : "Final"}</dd>
            </div>
            <div>
              <dt className="text-muted">Age</dt>
              <dd className="text-foreground">
                <RelativeTime value={item.created_at} />
              </dd>
            </div>
            <div>
              <dt className="text-muted">Approval due</dt>
              <dd className="text-foreground">
                <DueCell value={item.approval_due_at} />
              </dd>
            </div>
          </dl>
        </Link>
      ))}
    </div>
  );
}

function ApprovalsPanel({
  approvals,
  isError,
  error,
  refetch,
}: {
  approvals: ReturnType<typeof useApprovals>["data"];
  isError: boolean;
  error: unknown;
  refetch: () => void;
}) {
  const items = approvals?.items ?? [];
  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle as="h2">Pending approvals</CardTitle>
          <p className="mt-1 text-xs text-muted">Read-only; the console never approves.</p>
        </div>
        <Pill tone={items.length ? "warning" : "neutral"}>{items.length}</Pill>
      </CardHeader>
      <CardContent>
        {isError ? <SectionError section="Approvals" error={error} onRetry={refetch} /> : null}
        {!isError && items.length === 0 ? (
          <p className="text-sm text-muted">No pending approvals.</p>
        ) : null}
        {items.length ? (
          <TableWrap label="Pending approvals">
            <Table caption="Pending approvals">
              <THead>
                <tr>
                  <Th>Case</Th>
                  <Th>Action</Th>
                  <Th>Due</Th>
                  <Th className="text-right">Benefit</Th>
                </tr>
              </THead>
              <TBody>
                {items.map((item) => (
                  <tr key={item.approval_id ?? item.case_id}>
                    <Td>
                      <Link
                        to={`/cases/${item.case_id ?? ""}`}
                        className="font-mono text-xs text-accent hover:underline"
                      >
                        {String(item.case_id ?? "").slice(0, 8)}
                      </Link>
                    </Td>
                    <Td>{actionLabel(item.action)}</Td>
                    <Td>
                      <DueCell value={item.approval_due_at} />
                    </Td>
                    <Td className="text-right font-mono text-xs tabular-nums">
                      {formatCents(item.benefit_cents)}
                    </Td>
                  </tr>
                ))}
              </TBody>
            </Table>
          </TableWrap>
        ) : null}
      </CardContent>
    </Card>
  );
}

function SourceHealthPanel({
  watermarks,
  isError,
  error,
  refetch,
}: {
  watermarks: ReturnType<typeof useWatermarks>["data"];
  isError: boolean;
  error: unknown;
  refetch: () => void;
}) {
  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle as="h2">Source health</CardTitle>
          <p className="mt-1 text-xs text-muted">
            Watermark {watermarks?.global_watermark ? <Timestamp value={watermarks.global_watermark} /> : "unavailable"}
          </p>
        </div>
        <Pill tone="neutral">
          {watermarks?.sources.length ?? 0}{" "}
          {(watermarks?.sources.length ?? 0) === 1 ? "source" : "sources"}
        </Pill>
      </CardHeader>
      <CardContent>
        {isError ? <SectionError section="Source health" error={error} onRetry={refetch} /> : null}
        {!isError && !watermarks?.sources.length ? (
          <p className="text-sm text-muted">No source watermarks yet.</p>
        ) : null}
        <ul className="space-y-2">
          {watermarks?.sources.map((source) => (
            <li key={source.source_id} className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2 last:border-0 last:pb-0">
              <div className="min-w-0">
                <p className="truncate font-mono text-xs text-foreground">{source.source_id}</p>
                <p className="text-[11px] text-muted">
                  {formatNumber(source.event_count)} events · lag {formatDuration(source.lag_seconds)}
                </p>
              </div>
              <SourceStatusPill status={source.status} />
            </li>
          ))}
        </ul>
        {watermarks?.gaps.length ? (
          <div className="mt-3 border-t border-border pt-3">
            <p className="text-xs font-medium text-warning">Open gaps</p>
            <ul className="mt-1 space-y-1 text-xs text-muted">
              {watermarks.gaps.map((gap, index) => (
                <li key={index}>
                  <span className="font-mono text-foreground">{String(gap.source_id ?? "unknown")}</span>{" "}
                  {String(gap.opened_at ?? "—")} → {String(gap.closed_at ?? "open")}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}

function PlansPanel({
  plans,
  runId,
  isError,
  error,
  refetch,
}: {
  plans: ReturnType<typeof useQueuePlans>["data"];
  runId: string;
  isError: boolean;
  error: unknown;
  refetch: () => void;
}) {
  const items = plans?.items ?? [];
  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle as="h2">Shift plans</CardTitle>
          <p className="mt-1 text-xs text-muted">Capacity and triage order.</p>
        </div>
        <Link to={withRun("/plans", runId)} className="text-xs font-medium text-accent hover:underline">
          All plans
        </Link>
      </CardHeader>
      <CardContent>
        {isError ? <SectionError section="Shift plans" error={error} onRetry={refetch} /> : null}
        {!isError && items.length === 0 ? <p className="text-sm text-muted">No plans yet.</p> : null}
        {items.length ? (
          <TableWrap label="Latest shift plans">
            <Table caption="Latest shift plans">
              <THead>
                <tr>
                  <Th>Plan</Th>
                  <Th>Shift</Th>
                  <Th>Rev</Th>
                  <Th className="text-right">Selected</Th>
                  <Th className="text-right">Deferred</Th>
                </tr>
              </THead>
              <TBody>
                {items.map((plan) => (
                  <tr key={plan.plan_id}>
                    <Td>
                      <Link
                        to={`/plans/${plan.plan_id}`}
                        className="font-mono text-xs text-accent hover:underline"
                      >
                        {shortHash(plan.plan_id, 8)}
                      </Link>
                    </Td>
                    <Td className="max-w-[10rem] truncate text-xs">{plan.shift_key ?? "—"}</Td>
                    <Td className="text-xs">r{plan.revision}</Td>
                    <Td className="text-right font-mono text-xs">{plan.selected.length}</Td>
                    <Td className="text-right font-mono text-xs">{plan.deferred.length}</Td>
                  </tr>
                ))}
              </TBody>
            </Table>
          </TableWrap>
        ) : null}
      </CardContent>
    </Card>
  );
}

function AlarmsPanel({
  alarms,
  isError,
  error,
  refetch,
}: {
  alarms: ReturnType<typeof useAlarms>["data"];
  isError: boolean;
  error: unknown;
  refetch: () => void;
}) {
  const items = alarms?.items ?? [];
  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle as="h2">Recent alarms</CardTitle>
          <p className="mt-1 text-xs text-muted">Latest 100 detector alarms.</p>
        </div>
        <Pill tone="neutral">{items.length}</Pill>
      </CardHeader>
      <CardContent>
        {isError ? <SectionError section="Alarms" error={error} onRetry={refetch} /> : null}
        {!isError && items.length === 0 ? <p className="text-sm text-muted">No alarms yet.</p> : null}
        {items.length ? (
          <TableWrap label="Recent detector alarms">
            <Table caption="Recent detector alarms">
              <THead>
                <tr>
                  <Th>Family</Th>
                  <Th>Archetype</Th>
                  <Th className="text-right">π</Th>
                  <Th>Raised</Th>
                </tr>
              </THead>
              <TBody>
                {items.map((alarm, index) => (
                  <tr key={`${alarm.family ?? "alarm"}-${index}`}>
                    <Td className="font-mono text-xs">{alarm.family ?? "—"}</Td>
                    <Td className="text-xs">{humanize(alarm.archetype_family)}</Td>
                    <Td className="text-right font-mono text-xs tabular-nums">
                      {formatProbability(alarm.calibrated_probability)}
                    </Td>
                    <Td>
                      <RelativeTime value={alarm.raised_at} className="text-xs text-muted" />
                    </Td>
                  </tr>
                ))}
              </TBody>
            </Table>
          </TableWrap>
        ) : null}
      </CardContent>
    </Card>
  );
}

export function QueuePage() {
  usePageTitle("Case queue");
  const runId = useRunId();
  const { session } = useSessionContext();
  const [params, setParams] = useSearchParams();
  const filters = useMemo<QueueFilters>(
    () => ({
      status: params.get("status") ?? undefined,
      archetype_family: params.get("archetype_family") ?? undefined,
      cursor: params.get("cursor") ?? undefined,
    }),
    [params],
  );

  const cases = useCases(runId, filters);
  const metrics = useMetrics(runId);
  const approvals = useApprovals(runId);
  const watermarks = useWatermarks(runId);
  const plans = useQueuePlans(runId);
  const alarms = useAlarms(runId);

  function applyFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const status = String(form.get("status") ?? "");
    const archetype = String(form.get("archetype_family") ?? "").trim();
    const next = new URLSearchParams();
    if (runId) next.set("run_id", runId);
    if (status) next.set("status", status);
    if (archetype) next.set("archetype_family", archetype);
    setParams(next);
  }

  function clearFilters() {
    const next = new URLSearchParams();
    if (runId) next.set("run_id", runId);
    setParams(next);
  }

  function removeFilter(key: "status" | "archetype_family") {
    const next = new URLSearchParams(params);
    next.delete(key);
    next.delete("cursor");
    setParams(next);
  }

  function nextPage() {
    if (!cases.data?.next_cursor) return;
    const next = new URLSearchParams(params);
    next.set("cursor", cases.data.next_cursor);
    setParams(next);
  }

  function firstPage() {
    const next = new URLSearchParams(params);
    next.delete("cursor");
    setParams(next);
  }

  const activeFilterCount = Number(Boolean(filters.status)) + Number(Boolean(filters.archetype_family));
  const items = cases.data?.items ?? [];
  const approvalCount = approvals.data ? approvals.data.items.length : null;
  const gapCount = metrics.data?.open_gaps ?? (watermarks.data ? watermarks.data.gaps.length : null);
  const sourceLags = watermarks.data?.sources
    .map((source) => source.lag_seconds ?? 0)
    .filter((lag) => Number.isFinite(lag)) ?? [];
  const watermarkAge =
    metrics.data?.watermark_age_seconds ?? (sourceLags.length ? Math.max(...sourceLags) : null);
  const metricsError = metrics.isError ? metrics.error : null;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={
          <span>
            Run <span className="font-mono text-foreground">{runId || "—"}</span>
          </span>
        }
        title="Case queue"
        description="Read-only triage queue for the selected run. Start with the exceptions, then open the evidence."
        actions={
          <>
            <Link to={withRun("/audit", runId)} className={buttonStyles({ variant: "secondary", size: "md" })}>
              <ShieldCheck size={15} aria-hidden="true" />
              Audit
            </Link>
            {session?.demo_mode ? (
              <Link to={withRun("/scenarios", runId)} className={buttonStyles({ variant: "secondary", size: "md" })}>
                <Funnel size={15} aria-hidden="true" />
                Scenarios
              </Link>
            ) : null}
          </>
        }
      />

      {metrics.data?.audit_chain_ok === false ? (
        <Banner tone="danger" title="Audit chain is broken">
          Stop and follow the audit-chain runbook before serving more decisions.
        </Banner>
      ) : null}

      <QueueKpis
        metrics={metrics.data}
        metricsError={metricsError}
        onRetry={() => void metrics.refetch()}
        approvalCount={approvalCount}
        gapCount={gapCount}
        watermarkAge={watermarkAge}
      />

      <Section title="Filters" description="Filters are URL-driven and preserve the run.">
        <Card>
          <CardContent>
            <form
              key={`${filters.status ?? ""}|${filters.archetype_family ?? ""}`}
              onSubmit={applyFilters}
              className="space-y-3"
            >
              <div className="flex flex-wrap items-end gap-3">
                <div className="min-w-40">
                  <label htmlFor="queue-status" className="block text-xs font-medium text-muted">
                    Status
                  </label>
                  <select
                    id="queue-status"
                    name="status"
                    defaultValue={filters.status ?? ""}
                    className="mt-1 h-9 w-full rounded-md border border-border-strong bg-inset px-2 text-sm text-foreground"
                  >
                    <option value="">Any status</option>
                    {STATUS_OPTIONS.map((status) => (
                      <option key={status} value={status}>
                        {statusLabel(status)}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="min-w-48 flex-1">
                  <label htmlFor="queue-archetype" className="block text-xs font-medium text-muted">
                    Archetype
                  </label>
                  <input
                    id="queue-archetype"
                    name="archetype_family"
                    defaultValue={filters.archetype_family ?? ""}
                    placeholder="e.g. phantom_receipt"
                    className="mt-1 h-9 w-full rounded-md border border-border-strong bg-inset px-2.5 text-sm text-foreground placeholder:text-muted/70"
                  />
                </div>
                <Button type="submit" variant="primary">
                  Apply filters
                </Button>
                <Button type="button" variant="ghost" onClick={clearFilters} disabled={activeFilterCount === 0}>
                  Clear
                </Button>
              </div>
              {activeFilterCount ? (
                <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
                  <span>Active:</span>
                  {filters.status ? (
                    <button
                      type="button"
                      onClick={() => removeFilter("status")}
                      className="inline-flex items-center gap-1 rounded-full border border-border bg-raised px-2 py-0.5 text-foreground"
                    >
                      {statusLabel(filters.status)}
                      <X size={11} aria-hidden="true" />
                      <span className="sr-only">Remove status filter</span>
                    </button>
                  ) : null}
                  {filters.archetype_family ? (
                    <button
                      type="button"
                      onClick={() => removeFilter("archetype_family")}
                      className="inline-flex items-center gap-1 rounded-full border border-border bg-raised px-2 py-0.5 text-foreground"
                    >
                      {filters.archetype_family}
                      <X size={11} aria-hidden="true" />
                      <span className="sr-only">Remove archetype filter</span>
                    </button>
                  ) : null}
                </div>
              ) : null}
            </form>
          </CardContent>
        </Card>
      </Section>

      <Section
        title="Cases"
        description={
          cases.data
            ? `Showing ${formatNumber(items.length)} case${items.length === 1 ? "" : "s"}`
            : "Loading case queue"
        }
      >
        {cases.isPending ? <TableSkeleton /> : null}
        {cases.isError ? (
          <ErrorState error={cases.error} title="The case queue could not be loaded" onRetry={() => void cases.refetch()} />
        ) : null}
        {!cases.isPending && !cases.isError && items.length === 0 ? (
          <EmptyState
            title={activeFilterCount ? "No cases match these filters" : "No cases yet"}
            description={
              activeFilterCount
                ? "Clear the filters or change the run."
                : session?.demo_mode
                  ? "Start the demo scenario from Scenarios, or wait for the worker to process events."
                  : "The queue will populate when the worker processes events for this run."
            }
            action={
              activeFilterCount ? (
                <Button variant="secondary" onClick={clearFilters}>
                  Clear filters
                </Button>
              ) : session?.demo_mode ? (
                <Link to={withRun("/scenarios", runId)} className={buttonStyles({ variant: "primary" })}>
                  Open scenarios
                </Link>
              ) : null
            }
          />
        ) : null}
        {items.length ? (
          <>
            <div className="hidden md:block">
              <CaseTable cases={items} />
            </div>
            <MobileCaseList cases={items} />
            <div className="mt-3 flex flex-wrap items-center gap-2">
              {filters.cursor ? (
                <Button variant="secondary" size="sm" onClick={firstPage}>
                  <ArrowLeft size={14} aria-hidden="true" />
                  Back to first page
                </Button>
              ) : null}
              {cases.data?.next_cursor ? (
                <Button variant="secondary" size="sm" onClick={nextPage}>
                  Next page
                  <ArrowRight size={14} aria-hidden="true" />
                </Button>
              ) : null}
            </div>
          </>
        ) : null}
      </Section>

      <div className="grid gap-4 xl:grid-cols-2">
        <ApprovalsPanel
          approvals={approvals.data}
          isError={approvals.isError}
          error={approvals.error}
          refetch={() => void approvals.refetch()}
        />
        <SourceHealthPanel
          watermarks={watermarks.data}
          isError={watermarks.isError}
          error={watermarks.error}
          refetch={() => void watermarks.refetch()}
        />
        <PlansPanel
          plans={plans.data}
          runId={runId}
          isError={plans.isError}
          error={plans.error}
          refetch={() => void plans.refetch()}
        />
        <AlarmsPanel
          alarms={alarms.data}
          isError={alarms.isError}
          error={alarms.error}
          refetch={() => void alarms.refetch()}
        />
      </div>

      <Legend />
    </div>
  );
}
