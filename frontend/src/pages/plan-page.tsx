import { ArrowLeft, ArrowRight, Scales } from "@phosphor-icons/react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { Breadcrumbs } from "@/components/ui/breadcrumbs";
import { Button, buttonStyles } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { Fact, FactGrid } from "@/components/ui/fact";
import { HashValue } from "@/components/ui/hash";
import { PageSkeleton } from "@/components/ui/loading";
import { Meter } from "@/components/ui/meter";
import { PageHeader } from "@/components/ui/page-header";
import { Pill } from "@/components/ui/status-pill";
import { Table, TableWrap, TBody, Td, Th, THead } from "@/components/ui/table";
import { Timestamp } from "@/components/ui/time";
import {
  actionLabel,
  formatCents,
  formatDecimal,
  humanize,
  reasonLabel,
  shortHash,
} from "@/lib/format";
import { usePlan } from "@/lib/queries";
import type { ActionPlan, PlanItem } from "@/lib/types";
import { usePageTitle, useSyncRunId } from "@/hooks/use-run-id";

type Disposition = "selected" | "deferred" | "suppressed";

const DISPOSITIONS: Disposition[] = ["selected", "deferred", "suppressed"];

const CAPACITY_LABELS: Record<string, string> = {
  controller_minutes: "Controller minutes",
  supervisor_minutes: "Supervisor minutes",
  qa_minutes: "QA minutes",
  alert_cap: "Alert cap",
  audit_reserve_minutes: "Audit reserve minutes",
  controller_overrun_minutes: "Controller overrun",
  qa_overrun_minutes: "QA overrun",
};

function dispositionLabel(value: Disposition): string {
  return value.charAt(0).toUpperCase() + value.slice(1);
}

function CapacityCard({ plan }: { plan: ActionPlan }) {
  const capacity = Object.entries(plan.capacity ?? {});
  const overruns = capacity.filter(([key, value]) => key.includes("overrun") && value > 0);
  const selectedMinutes = plan.selected.reduce((total, item) => total + (item.minutes ?? 0), 0);
  return (
    <Card>
      <CardHeader>
        <CardTitle as="h2">Capacity ledger</CardTitle>
        {overruns.length ? <Pill tone="danger">Overrun</Pill> : <Pill tone="success">Within budget</Pill>}
      </CardHeader>
      <CardContent className="space-y-4">
        <Meter
          value={selectedMinutes}
          max={plan.capacity_minutes}
          label="Selected workload / controller capacity"
          valueLabel={`${selectedMinutes} / ${plan.capacity_minutes} min`}
          tone={overruns.length ? "danger" : "accent"}
        />
        <FactGrid>
          {capacity.map(([key, value]) => (
            <Fact key={key} label={CAPACITY_LABELS[key] ?? humanize(key)} mono>
              {value}
            </Fact>
          ))}
          <Fact label="Selected items" mono>
            {plan.selected.length}
          </Fact>
          <Fact label="Deferred items" mono>
            {plan.deferred.length}
          </Fact>
          <Fact label="Suppressed items" mono>
            {plan.suppressed.length}
          </Fact>
        </FactGrid>
        <p className="text-xs text-muted">
          The meter is an indicative total. The capacity ledger and per-item overrun flags are
          authoritative.
        </p>
      </CardContent>
    </Card>
  );
}

function ItemTable({ items, disposition }: { items: PlanItem[]; disposition: Disposition }) {
  if (!items.length) {
    return (
      <EmptyState
        title={`No ${dispositionLabel(disposition).toLowerCase()} items`}
        description="This disposition is empty for the plan."
      />
    );
  }
  return (
    <TableWrap label={`${dispositionLabel(disposition)} plan items`}>
      <Table caption={`${dispositionLabel(disposition)} items in this plan`}>
        <THead>
          <tr>
            <Th>Case</Th>
            <Th className="text-right">Rank</Th>
            <Th>Action</Th>
            <Th>Reason</Th>
            <Th className="text-right">Priority</Th>
            <Th className="text-right">Minutes</Th>
            <Th className="text-right">Benefit</Th>
            <Th className="text-right">Adjusted</Th>
            <Th>Flags</Th>
            <Th>Expires</Th>
          </tr>
        </THead>
        <TBody>
          {items.map((item) => (
            <tr key={`${item.case_id}-${item.rank ?? item.reason_code}`} className="hover:bg-raised/50">
              <Td>
                <Link
                  to={`/cases/${item.case_id}`}
                  className="font-mono text-xs font-medium text-accent hover:underline"
                >
                  {item.case_id.slice(0, 8)}
                </Link>
              </Td>
              <Td className="text-right font-mono text-xs tabular-nums">{item.rank ?? "—"}</Td>
              <Td className="text-xs">{actionLabel(item.action)}</Td>
              <Td>
                <div className="flex flex-col gap-0.5">
                  <span className="text-xs">{reasonLabel(item.reason_code)}</span>
                  <span className="font-mono text-[10px] text-muted">{item.reason_code}</span>
                </div>
              </Td>
              <Td className="text-right font-mono text-xs tabular-nums">{formatDecimal(item.priority, 3)}</Td>
              <Td className="text-right font-mono text-xs tabular-nums">{item.minutes}</Td>
              <Td className="text-right font-mono text-xs tabular-nums">{formatCents(item.benefit_cents)}</Td>
              <Td className="text-right font-mono text-xs tabular-nums">
                {formatCents(item.adjusted_benefit_cents)}
              </Td>
              <Td>
                <div className="flex flex-wrap gap-1">
                  {item.capacity_overrun ? <Pill tone="danger">Overrun</Pill> : null}
                  {item.near_tie ? <Pill tone="warning">Near tie</Pill> : null}
                  {!item.capacity_overrun && !item.near_tie ? <span className="text-xs text-muted">—</span> : null}
                </div>
              </Td>
              <Td>
                <Timestamp value={item.expires_at} className="text-xs" />
              </Td>
            </tr>
          ))}
        </TBody>
      </Table>
    </TableWrap>
  );
}

export function PlanPage() {
  const { planId } = useParams();
  const planQuery = usePlan(planId);
  const plan = planQuery.data;
  const [disposition, setDisposition] = useState<Disposition>("selected");
  usePageTitle(plan ? `Plan ${plan.plan_id.slice(0, 8)}` : "Plan");
  useSyncRunId(plan?.run_id);

  if (planQuery.isPending) return <PageSkeleton label="Loading plan" />;
  if (planQuery.isError) {
    return <ErrorState error={planQuery.error} onRetry={() => void planQuery.refetch()} />;
  }
  if (!plan) return null;

  const items = plan[disposition];
  const counts: Record<Disposition, number> = {
    selected: plan.selected.length,
    deferred: plan.deferred.length,
    suppressed: plan.suppressed.length,
  };

  return (
    <div className="space-y-6">
      <Breadcrumbs
        items={[
          { label: "Queue", to: `/?run_id=${encodeURIComponent(plan.run_id)}` },
          { label: "Plans", to: `/plans?run_id=${encodeURIComponent(plan.run_id)}` },
          { label: shortHash(plan.plan_id, 8) },
        ]}
      />
      <PageHeader
        title={`Plan ${plan.plan_id.slice(0, 8)}`}
        description={
          <span>
            Shift <span className="font-mono text-foreground">{plan.shift_key ?? "—"}</span> · revision{" "}
            {plan.revision}
          </span>
        }
        actions={
          <>
            {plan.previous_plan_id ? (
              <Link
                to={`/plans/${plan.previous_plan_id}`}
                className={buttonStyles({ variant: "secondary", size: "md" })}
              >
                <ArrowLeft size={14} aria-hidden="true" />
                Previous revision
              </Link>
            ) : null}
            <Link
              to={`/?run_id=${encodeURIComponent(plan.run_id)}`}
              className={buttonStyles({ variant: "secondary", size: "md" })}
            >
              Queue
              <ArrowRight size={14} aria-hidden="true" />
            </Link>
          </>
        }
      />

      <div className="flex flex-wrap items-center gap-2">
        <Pill tone="info">Revision {plan.revision}</Pill>
        <Pill tone="neutral">{plan.policy_version ?? "policy"}</Pill>
        {plan.previous_plan_id ? (
          <Pill tone="neutral">Supersedes {shortHash(plan.previous_plan_id, 8)}</Pill>
        ) : (
          <Pill tone="success">First revision</Pill>
        )}
      </div>

      <Card>
        <CardHeader>
          <CardTitle as="h2">Plan identity</CardTitle>
          <Scales size={18} aria-hidden="true" className="text-muted" />
        </CardHeader>
        <CardContent>
          <FactGrid>
            <Fact label="Plan id" mono>
              <span className="break-all">{plan.plan_id}</span>
            </Fact>
            <Fact label="Plan hash">
              <HashValue value={plan.plan_hash} label="plan hash" />
            </Fact>
            <Fact label="Policy hash">
              <HashValue value={plan.policy_hash} label="policy hash" />
            </Fact>
            <Fact label="Created">
              <Timestamp value={plan.created_at} />
            </Fact>
            <Fact label="Shift start">
              <Timestamp value={plan.shift_start} />
            </Fact>
            <Fact label="Shift end">
              <Timestamp value={plan.shift_end} />
            </Fact>
          </FactGrid>
          <p className="mt-4 text-xs text-muted">
            Old plans are immutable; a revision links to its predecessor.
          </p>
        </CardContent>
      </Card>

      <section aria-label="Capacity and items" className="space-y-4">
        <CapacityCard plan={plan} />
        <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Plan disposition">
          {DISPOSITIONS.map((value) => {
            const active = value === disposition;
            return (
              <Button
                key={value}
                variant={active ? "primary" : "secondary"}
                size="sm"
                aria-pressed={active}
                onClick={() => setDisposition(value)}
              >
                {dispositionLabel(value)}
                <span className="font-mono text-[10px] opacity-70">{counts[value]}</span>
              </Button>
            );
          })}
        </div>
        <ItemTable items={items} disposition={disposition} />
      </section>
    </div>
  );
}
