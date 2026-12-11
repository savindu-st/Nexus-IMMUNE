import { ArrowLeft, ArrowRight, FileText } from "@phosphor-icons/react";
import { Link, useSearchParams } from "react-router-dom";

import { Breadcrumbs } from "@/components/ui/breadcrumbs";
import { Button, buttonStyles } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { TableSkeleton } from "@/components/ui/loading";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableWrap, TBody, Td, Th, THead } from "@/components/ui/table";
import { RelativeTime } from "@/components/ui/time";
import { formatNumber, shortHash } from "@/lib/format";
import { usePlans } from "@/lib/queries";
import { usePageTitle, useRunId, withRun } from "@/hooks/use-run-id";

export function PlansPage() {
  usePageTitle("Shift plans");
  const runId = useRunId();
  const [params, setParams] = useSearchParams();
  const cursor = params.get("cursor") ?? undefined;
  const plans = usePlans(runId, cursor);
  const items = plans.data?.items ?? [];

  function firstPage() {
    const next = new URLSearchParams(params);
    next.delete("cursor");
    setParams(next);
  }

  function nextPage() {
    if (!plans.data?.next_cursor) return;
    const next = new URLSearchParams(params);
    next.set("cursor", plans.data.next_cursor);
    setParams(next);
  }

  return (
    <div className="space-y-6">
      <Breadcrumbs items={[{ label: "Queue", to: withRun("/", runId) }, { label: "Plans" }]} />
      <PageHeader
        eyebrow={
          <span>
            Run <span className="font-mono text-foreground">{runId || "—"}</span>
          </span>
        }
        title="Shift plans"
        description="Immutable triage plans with capacity math and revision history."
        actions={
          <Link to={withRun("/", runId)} className={buttonStyles({ variant: "secondary", size: "md" })}>
            <ArrowLeft size={14} aria-hidden="true" />
            Queue
          </Link>
        }
      />

      {plans.isPending ? <TableSkeleton /> : null}
      {plans.isError ? (
        <ErrorState error={plans.error} title="Shift plans could not be loaded" onRetry={() => void plans.refetch()} />
      ) : null}
      {!plans.isPending && !plans.isError && items.length === 0 ? (
        <EmptyState
          icon={<FileText size={20} />}
          title="No plans yet"
          description="A plan appears when triage runs for a shift."
        />
      ) : null}
      {items.length ? (
        <>
          <TableWrap label="Shift plans">
            <Table caption="Shift plans">
              <THead>
                <tr>
                  <Th>Plan</Th>
                  <Th>Shift</Th>
                  <Th>Revision</Th>
                  <Th className="text-right">Selected</Th>
                  <Th className="text-right">Deferred</Th>
                  <Th className="text-right">Suppressed</Th>
                  <Th>Created</Th>
                </tr>
              </THead>
              <TBody>
                {items.map((plan) => (
                  <tr key={plan.plan_id} className="hover:bg-raised/50">
                    <Td>
                      <Link
                        to={`/plans/${plan.plan_id}`}
                        className="font-mono text-xs font-medium text-accent hover:underline"
                      >
                        {shortHash(plan.plan_id, 8)}
                      </Link>
                    </Td>
                    <Td className="max-w-[16rem] truncate font-mono text-xs">{plan.shift_key ?? "—"}</Td>
                    <Td>r{plan.revision}</Td>
                    <Td className="text-right font-mono tabular-nums">{formatNumber(plan.selected.length)}</Td>
                    <Td className="text-right font-mono tabular-nums">{formatNumber(plan.deferred.length)}</Td>
                    <Td className="text-right font-mono tabular-nums">{formatNumber(plan.suppressed.length)}</Td>
                    <Td>
                      <RelativeTime value={plan.created_at} className="text-xs text-muted" />
                    </Td>
                  </tr>
                ))}
              </TBody>
            </Table>
          </TableWrap>
          <div className="flex flex-wrap gap-2">
            {cursor ? (
              <Button variant="secondary" size="sm" onClick={firstPage}>
                <ArrowLeft size={14} aria-hidden="true" />
                Back to first page
              </Button>
            ) : null}
            {plans.data?.next_cursor ? (
              <Button variant="secondary" size="sm" onClick={nextPage}>
                Next page
                <ArrowRight size={14} aria-hidden="true" />
              </Button>
            ) : null}
          </div>
        </>
      ) : null}
    </div>
  );
}
