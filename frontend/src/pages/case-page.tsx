import {
  ArrowLeft,
  ArrowRight,
  Clock,
  FileText,
  ShieldWarning,
} from "@phosphor-icons/react";
import { Link, useParams } from "react-router-dom";

import { Banner } from "@/components/ui/banner";
import { Button, buttonStyles } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState, SectionError } from "@/components/ui/error-state";
import { Fact, FactGrid } from "@/components/ui/fact";
import { CopyButton, HashValue } from "@/components/ui/hash";
import { PageSkeleton, Skeleton } from "@/components/ui/loading";
import { PageHeader, Section } from "@/components/ui/page-header";
import { BasisPill, CaseStatusPill, Pill } from "@/components/ui/status-pill";
import { SeverityBar } from "@/components/ui/severity";
import { Table, TableWrap, TBody, Td, Th, THead } from "@/components/ui/table";
import { RelativeTime, Timestamp } from "@/components/ui/time";
import {
  actionLabel,
  executionLabel,
  formatDecimal,
  formatProbability,
  humanize,
  reasonLabel,
} from "@/lib/format";
import { useAuditEntries, useCase, useEvidence, usePlan, useTasks } from "@/lib/queries";
import type { EvidenceItem } from "@/lib/types";
import { usePageTitle, useRunId, useSyncRunId, withRun } from "@/hooks/use-run-id";

function Breadcrumbs({ runId }: { runId: string }) {
  return (
    <Link
      to={withRun("/", runId)}
      className="inline-flex items-center gap-1.5 text-xs font-medium text-muted hover:text-foreground"
    >
      <ArrowLeft size={13} aria-hidden="true" />
      Queue
    </Link>
  );
}

function SectionNav() {
  const links = [
    ["decision", "Decision"],
    ["timeline", "Timeline"],
    ["evidence", "Evidence"],
    ["tasks", "Tasks"],
    ["plan", "Plan"],
    ["activity", "Activity"],
  ] as const;
  return (
    <nav aria-label="On this page" className="hidden xl:block">
      <p className="text-[11px] font-medium text-muted">On this page</p>
      <ul className="mt-2 space-y-1 border-l border-border">
        {links.map(([id, label]) => (
          <li key={id}>
            <a
              href={`#${id}`}
              className="-ml-px block border-l border-transparent pl-3 text-xs text-muted hover:border-accent hover:text-foreground"
            >
              {label}
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}

function DecisionCard({
  detail,
}: {
  detail: NonNullable<ReturnType<typeof useCase>["data"]>;
}) {
  return (
    <Card id="decision" className="scroll-mt-24">
      <CardHeader>
        <CardTitle as="h2">Decision</CardTitle>
        <Pill tone="neutral">read-only</Pill>
      </CardHeader>
      <CardContent>
        <FactGrid>
          <Fact label="Severity">
            <SeverityBar value={detail.severity} />
          </Fact>
          <Fact label="Priority" mono>
            {formatDecimal(detail.priority, 2)}
          </Fact>
          <Fact label="Action">{actionLabel(detail.action)}</Fact>
          <Fact label="Execution">{executionLabel(detail.execution_mode)}</Fact>
          <Fact label="Approval role">{detail.approver_role ?? "—"}</Fact>
          <Fact label="Approval due">
            <Timestamp value={detail.approval_due_at} />
          </Fact>
          <Fact label="Canonical revision" mono>
            {detail.canonical_state_revision ?? "—"}
          </Fact>
          <Fact label="Plan revision required">
            {detail.plan_revision_required ? "Yes" : "No"}
          </Fact>
          <Fact label="Approval ref" mono>
            {detail.approval_ref ? <HashValue value={detail.approval_ref} label="approval reference" /> : "—"}
          </Fact>
        </FactGrid>
      </CardContent>
    </Card>
  );
}

function TimelineCard({
  detail,
}: {
  detail: NonNullable<ReturnType<typeof useCase>["data"]>;
}) {
  return (
    <Card id="timeline" className="scroll-mt-24">
      <CardHeader>
        <CardTitle as="h2">Timeline</CardTitle>
      </CardHeader>
      <CardContent>
        <FactGrid>
          <Fact label="Created">
            <Timestamp value={detail.created_at} />
          </Fact>
          <Fact label="First seen">
            <Timestamp value={detail.first_seen} />
          </Fact>
          <Fact label="Last seen">
            <Timestamp value={detail.last_seen} />
          </Fact>
          <Fact label="Finalized">
            <Timestamp value={detail.finalized_at} />
          </Fact>
          <Fact label="Window start">
            <Timestamp value={detail.window_start} />
          </Fact>
          <Fact label="Window end">
            <Timestamp value={detail.window_end} />
          </Fact>
          <Fact label="Location" mono>
            {detail.resolved_location_id ?? detail.zone_id ?? "—"}
          </Fact>
          <Fact label="Lot" mono>
            {detail.lot_id ?? "—"}
          </Fact>
          <Fact label="Close reason">{detail.close_reason ? humanize(detail.close_reason) : "—"}</Fact>
        </FactGrid>
      </CardContent>
    </Card>
  );
}

function EvidenceCard({ item, index }: { item: EvidenceItem; index: number }) {
  const detector = item.detector;
  return (
    <Card>
      <CardHeader>
        <div className="flex min-w-0 items-start gap-3">
          <span className="flex size-7 shrink-0 items-center justify-center rounded-full border border-border bg-raised font-mono text-xs text-muted">
            {index + 1}
          </span>
          <div className="min-w-0">
            <CardTitle className="break-words">{reasonLabel(item.reason_code)}</CardTitle>
            <p className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted">
              <span className="font-mono">{item.reason_code}</span>
              {detector?.family ? <span>· detector {detector.family}</span> : null}
              <span>· π {formatProbability(detector?.calibrated_probability)}</span>
            </p>
          </div>
        </div>
        <BasisPill provisional={item.provisional} />
      </CardHeader>
      <CardContent className="space-y-4">
        <FactGrid>
          <Fact label="GTIN" mono>
            {item.gtin ?? "—"}
          </Fact>
          <Fact label="Location" mono>
            {item.location_id ?? "—"}
          </Fact>
          <Fact label="Lot" mono>
            {item.lot_id ?? "—"}
          </Fact>
          <Fact label="Quantity" mono>
            {item.qty ?? "—"}
          </Fact>
          <Fact label="Deadline">
            <Timestamp value={item.deadline} />
          </Fact>
          <Fact label="State revision" mono>
            {item.state_revision}
          </Fact>
        </FactGrid>
        <details className="rounded-md border border-border bg-inset/60 px-3 py-2">
          <summary className="cursor-pointer text-xs font-medium text-foreground">
            Provenance and hashes
          </summary>
          <dl className="mt-3 grid gap-3 sm:grid-cols-2">
            <Fact label="Evidence version" mono>
              v{item.version}
            </Fact>
            <Fact label="Aggregate version" mono>
              {item.aggregate_version}
            </Fact>
            <Fact label="State hash">
              <HashValue value={item.state_hash} label="state hash" />
            </Fact>
            <Fact label="Baseline context">{detector?.baseline_context ?? "—"}</Fact>
            <Fact label="Shrinkage" mono>
              {formatDecimal(detector?.shrinkage, 3)}
            </Fact>
            <Fact label="Effective sample" mono>
              {formatDecimal(detector?.effective_sample, 0)}
            </Fact>
          </dl>
        </details>
      </CardContent>
    </Card>
  );
}

export function CasePage() {
  const { caseId } = useParams();
  usePageTitle(caseId ? `Case ${caseId.slice(0, 8)}` : "Case");
  const runId = useRunId();
  const detailQuery = useCase(caseId);
  const evidenceQuery = useEvidence(caseId);
  const tasksQuery = useTasks(caseId);
  const detail = detailQuery.data;
  const planQuery = usePlan(detail?.last_plan_id ?? undefined, Boolean(detail?.last_plan_id));
  const auditQuery = useAuditEntries(detail?.run_id ?? runId);

  useSyncRunId(detail?.run_id);

  if (detailQuery.isPending) return <PageSkeleton label="Loading case" />;
  if (detailQuery.isError) {
    return <ErrorState error={detailQuery.error} onRetry={() => void detailQuery.refetch()} />;
  }
  if (!detail) return null;

  const evidence = evidenceQuery.data?.items ?? [];
  const tasks = tasksQuery.data?.items ?? [];
  const plan = planQuery.data;
  const activity = auditQuery.data?.items.slice(0, 8) ?? [];

  return (
    <div className="space-y-6">
      <Breadcrumbs runId={detail.run_id} />
      <PageHeader
        title={`Case ${detail.case_id.slice(0, 8)}`}
        description={
          <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <span>{humanize(detail.primary_archetype)}</span>
            <span aria-hidden="true">·</span>
            <code className="break-all font-mono text-xs text-foreground">{detail.case_key}</code>
          </span>
        }
        actions={
          <>
            <CopyButton value={detail.case_id} label="Copy full case ID" />
            {detail.last_plan_id ? (
              <Link
                to={`/plans/${detail.last_plan_id}`}
                className={buttonStyles({ variant: "secondary", size: "md" })}
              >
                <FileText size={15} aria-hidden="true" />
                Open plan
              </Link>
            ) : null}
            <Button variant="ghost" size="md" onClick={() => void detailQuery.refetch()}>
              Refresh
            </Button>
          </>
        }
      />

      <div className="flex flex-wrap items-center gap-2">
        <CaseStatusPill status={detail.status} />
        <BasisPill provisional={detail.provisional_basis} />
        <Pill tone="neutral">{executionLabel(detail.execution_mode)}</Pill>
        {detail.episode_count && detail.episode_count > 1 ? (
          <Pill tone="neutral">{detail.episode_count} episodes</Pill>
        ) : null}
      </div>

      {detail.reconciliation_required ? (
        <Banner tone="danger" title="Reconciliation required">
          A completed control action was followed by a correction. Review the reconciliation
          record before taking further action.
        </Banner>
      ) : null}

      {detail.suppression_reason ? (
        <Banner tone="warning" title="Case suppression">
          {humanize(detail.suppression_reason)}
          {detail.suppression_expires_at ? (
            <> until <Timestamp value={detail.suppression_expires_at} /></>
          ) : null}
        </Banner>
      ) : null}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_10rem]">
        <div className="min-w-0 space-y-6">
          <div className="grid gap-4 lg:grid-cols-2">
            <DecisionCard detail={detail} />
            <TimelineCard detail={detail} />
          </div>

          <Section
            id="evidence"
            title="Evidence"
            description="Immutable evidence cards. Provenance and hashes are available in each disclosure."
            className="scroll-mt-24"
            actions={<Pill tone="neutral">{evidence.length}</Pill>}
          >
            {evidenceQuery.isPending ? (
              <div className="space-y-3">
                <Skeleton className="h-36 w-full" />
                <Skeleton className="h-36 w-full" />
              </div>
            ) : null}
            {evidenceQuery.isError ? (
              <SectionError
                section="Evidence"
                error={evidenceQuery.error}
                onRetry={() => void evidenceQuery.refetch()}
              />
            ) : null}
            {!evidenceQuery.isPending && !evidenceQuery.isError && evidence.length === 0 ? (
              <EmptyState title="No evidence yet" description="The evidence cards will appear when detection records one." />
            ) : null}
            <div className="space-y-3">
              {evidence.map((item, index) => (
                <EvidenceCard key={`${item.version}-${index}`} item={item} index={index} />
              ))}
            </div>
          </Section>

          <Section id="tasks" title="Action tasks" className="scroll-mt-24">
            {tasksQuery.isError ? (
              <SectionError section="Tasks" error={tasksQuery.error} onRetry={() => void tasksQuery.refetch()} />
            ) : null}
            {!tasksQuery.isError && tasks.length === 0 ? (
              <p className="text-sm text-muted">No action tasks.</p>
            ) : null}
            {tasks.length ? (
              <TableWrap label="Action tasks">
                <Table caption="Action tasks for this case">
                  <THead>
                    <tr>
                      <Th>Action</Th>
                      <Th>Role</Th>
                      <Th>Status</Th>
                      <Th>Due</Th>
                    </tr>
                  </THead>
                  <TBody>
                    {tasks.map((task, index) => (
                      <tr key={`${task.action ?? "task"}-${index}`}>
                        <Td>{actionLabel(task.action)}</Td>
                        <Td className="text-muted">{task.assigned_role ?? "—"}</Td>
                        <Td>
                          <Pill tone={task.status === "completed" ? "success" : "neutral"}>
                            {humanize(task.status)}
                          </Pill>
                        </Td>
                        <Td>
                          <Timestamp value={task.due_at} />
                        </Td>
                      </tr>
                    ))}
                  </TBody>
                </Table>
              </TableWrap>
            ) : null}
          </Section>

          <Section id="plan" title="Linked plan" className="scroll-mt-24">
            {planQuery.isError ? (
              <SectionError section="Linked plan" error={planQuery.error} onRetry={() => void planQuery.refetch()} />
            ) : null}
            {planQuery.isPending && detail.last_plan_id ? <Skeleton className="h-24 w-full" /> : null}
            {!planQuery.isPending && !plan && !planQuery.isError ? (
              <p className="text-sm text-muted">No linked plan yet.</p>
            ) : null}
            {plan ? (
              <Card>
                <CardContent className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <p className="text-sm font-medium text-foreground">
                      Revision {plan.revision} · {plan.shift_key ?? "shift"}
                    </p>
                    <div className="mt-1 text-xs text-muted">
                      Plan hash <HashValue value={plan.plan_hash} label="plan hash" />
                    </div>
                  </div>
                  <Link
                    to={`/plans/${plan.plan_id}`}
                    className={buttonStyles({ variant: "secondary", size: "sm" })}
                  >
                    Open plan
                    <ArrowRight size={13} aria-hidden="true" />
                  </Link>
                </CardContent>
              </Card>
            ) : null}
          </Section>

          <Section
            id="activity"
            title="Run activity"
            description="Recent audit entries for the whole run. The API has no case-scoped audit filter."
            className="scroll-mt-24"
            actions={
              <Link
                to={withRun("/audit", detail.run_id)}
                className="text-xs font-medium text-accent hover:underline"
              >
                View full audit
              </Link>
            }
          >
            {auditQuery.isError ? (
              <SectionError section="Run activity" error={auditQuery.error} onRetry={() => void auditQuery.refetch()} />
            ) : null}
            {!auditQuery.isError && activity.length === 0 ? (
              <p className="text-sm text-muted">No audit entries yet.</p>
            ) : null}
            {activity.length ? (
              <TableWrap label="Recent run activity">
                <Table caption="Recent run activity">
                  <THead>
                    <tr>
                      <Th>Seq</Th>
                      <Th>Event</Th>
                      <Th>Role</Th>
                      <Th>Occurred</Th>
                    </tr>
                  </THead>
                  <TBody>
                    {activity.map((entry) => (
                      <tr key={entry.seq}>
                        <Td className="font-mono text-xs tabular-nums">{entry.seq}</Td>
                        <Td className="font-mono text-xs">{entry.event_type}</Td>
                        <Td className="text-xs text-muted">{entry.actor_role}</Td>
                        <Td>
                          <RelativeTime value={entry.occurred_at} className="text-xs text-muted" />
                        </Td>
                      </tr>
                    ))}
                  </TBody>
                </Table>
              </TableWrap>
            ) : null}
          </Section>
        </div>

        <div className="hidden xl:block">
          <div className="sticky top-24 space-y-4">
            <SectionNav />
            <Card className="p-3">
              <p className="flex items-center gap-1.5 text-[11px] font-medium text-muted">
                <ShieldWarning size={13} aria-hidden="true" />
                Read-only
              </p>
              <p className="mt-1 text-[11px] leading-relaxed text-muted">
                Decisions and outcomes stay in the API/CLI with an explicit approver.
              </p>
            </Card>
            <Card className="p-3">
              <p className="flex items-center gap-1.5 text-[11px] font-medium text-muted">
                <Clock size={13} aria-hidden="true" />
                Freshness
              </p>
              <p className="mt-1 text-[11px] text-muted">Page rendered just now</p>
              <p className="mt-1 text-[11px] text-muted">
                Case created <RelativeTime value={detail.created_at} />
              </p>
            </Card>
          </div>
        </div>
      </div>
    </div>
  );
}
