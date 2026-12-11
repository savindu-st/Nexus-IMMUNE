import {
  CheckCircle,
  Clock,
  Database,
  ShieldCheck,
  WarningOctagon,
} from "@phosphor-icons/react";

import { Banner } from "@/components/ui/banner";
import { Card, CardContent, CardHeader, CardTitle, StatCard } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState, SectionError } from "@/components/ui/error-state";
import { Fact, FactGrid } from "@/components/ui/fact";
import { HashValue } from "@/components/ui/hash";
import { PageSkeleton } from "@/components/ui/loading";
import { PageHeader, Section } from "@/components/ui/page-header";
import { Pill } from "@/components/ui/status-pill";
import { Table, TableWrap, TBody, Td, Th, THead } from "@/components/ui/table";
import { RelativeTime, Timestamp } from "@/components/ui/time";
import { formatDuration, formatNumber, humanize } from "@/lib/format";
import { useAuditEntries, useAuditVerification, useMetrics } from "@/lib/queries";
import type { AuditVerification } from "@/lib/types";
import { usePageTitle, useRunId, withRun } from "@/hooks/use-run-id";
import { Link } from "react-router-dom";
import { buttonStyles } from "@/components/ui/button";

type VerificationState = "verified" | "pending" | "incident";

function verificationState(verification: AuditVerification): VerificationState {
  if (!verification.audit_chain_ok) return "incident";
  if (verification.audit_anchor_ok === false) return "incident";
  if (verification.audit_anchor_ok === null || verification.anchor_status === "unverified") {
    return "pending";
  }
  return "verified";
}

function StatusHero({ verification }: { verification: AuditVerification }) {
  const state = verificationState(verification);
  if (state === "incident") {
    const brokenChain = !verification.audit_chain_ok;
    return (
      <div className="rounded-lg border border-danger/40 bg-danger-surface p-5 text-danger" role="alert">
        <div className="flex items-start gap-3">
          <WarningOctagon size={24} weight="fill" aria-hidden="true" className="mt-0.5" />
          <div>
            <h2 className="text-lg font-semibold">
              {brokenChain ? "Incident: audit chain broken" : "Incident: audit anchor mismatch"}
            </h2>
            <p className="mt-1 text-sm opacity-90">
              {brokenChain
                ? "Stop and follow the audit-chain runbook before serving more decisions."
                : "The latest anchor does not match the recomputed head. Follow the audit-chain runbook."}
            </p>
          </div>
        </div>
      </div>
    );
  }
  if (state === "pending") {
    return (
      <div className="rounded-lg border border-info/30 bg-info-surface p-5 text-info" role="status">
        <div className="flex items-start gap-3">
          <Clock size={24} weight="fill" aria-hidden="true" className="mt-0.5" />
          <div>
            <h2 className="text-lg font-semibold">No audit anchor yet</h2>
            <p className="mt-1 text-sm opacity-90">
              Anchoring is pending. This is not a chain failure.
            </p>
          </div>
        </div>
      </div>
    );
  }
  return (
    <div className="rounded-lg border border-success/30 bg-success-surface p-5 text-success" role="status">
      <div className="flex items-start gap-3">
        <ShieldCheck size={24} weight="fill" aria-hidden="true" className="mt-0.5" />
        <div>
          <h2 className="text-lg font-semibold">Audit chain verified</h2>
          <p className="mt-1 text-sm opacity-90">
            The chain and the latest anchor agree. Head hash is available below.
          </p>
        </div>
      </div>
    </div>
  );
}

export function AuditPage() {
  usePageTitle("Audit");
  const runId = useRunId();
  const verificationQuery = useAuditVerification(runId);
  const entriesQuery = useAuditEntries(runId);
  const metricsQuery = useMetrics(runId);

  if (verificationQuery.isPending) return <PageSkeleton label="Verifying audit chain" />;
  if (verificationQuery.isError) {
    return (
      <ErrorState
        error={verificationQuery.error}
        title="The audit chain could not be verified"
        onRetry={() => void verificationQuery.refetch()}
      />
    );
  }

  const verification = verificationQuery.data;
  if (!verification) return null;
  const latest = verification.latest_anchor;
  const entries = entriesQuery.data?.items ?? [];
  const metrics = metricsQuery.data;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={
          <span>
            Run <span className="font-mono text-foreground">{runId || "—"}</span>
          </span>
        }
        title="Audit"
        description="Chain and anchor verification for this run. A failed verification is an incident, not a success state."
        actions={
          <Link to={withRun("/", runId)} className={buttonStyles({ variant: "secondary", size: "md" })}>
            Back to queue
          </Link>
        }
      />

      <StatusHero verification={verification} />

      {verificationState(verification) === "incident" ? (
        <Banner tone="danger" title="Do not serve more decisions">
          Follow the audit-chain runbook before continuing. The console is read-only and cannot
          repair the chain.
        </Banner>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle as="h2">Chain</CardTitle>
            <Pill tone={verification.audit_chain_ok ? "success" : "danger"}>
              {verification.audit_chain_ok ? "OK" : "Broken"}
            </Pill>
          </CardHeader>
          <CardContent>
            <FactGrid>
              <Fact label="Chain OK">{verification.audit_chain_ok ? "Yes" : "No"}</Fact>
              <Fact label="Anchor status">{humanize(verification.anchor_status)}</Fact>
              <Fact label="Anchor OK">
                {verification.audit_anchor_ok === null ? "—" : verification.audit_anchor_ok ? "Yes" : "No"}
              </Fact>
              <Fact label="Head hash" className="sm:col-span-2">
                <HashValue value={verification.head_hash} label="head hash" />
              </Fact>
              <Fact label="Anchor reason">{verification.anchor_reason ?? "—"}</Fact>
            </FactGrid>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle as="h2">Latest anchor</CardTitle>
            <Pill tone={latest ? "success" : "neutral"}>{latest ? "Anchored" : "None"}</Pill>
          </CardHeader>
          <CardContent>
            {latest ? (
              <FactGrid>
                <Fact label="Sequence" mono>
                  {latest.anchor_seq ?? "—"}
                </Fact>
                <Fact label="Anchored at">
                  <Timestamp value={latest.anchored_at} />
                </Fact>
                <Fact label="Sink">{latest.sink ?? "—"}</Fact>
                <Fact label="Head hash" className="sm:col-span-2">
                  <HashValue value={latest.head_hash} label="anchor head hash" />
                </Fact>
              </FactGrid>
            ) : (
              <p className="text-sm text-muted">No anchor recorded yet.</p>
            )}
          </CardContent>
        </Card>
      </div>

      <Section title="Run metrics">
        {metricsQuery.isError ? (
          <SectionError
            section="Run metrics"
            error={metricsQuery.error}
            onRetry={() => void metricsQuery.refetch()}
          />
        ) : null}
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard
            label="Events ingested"
            value={formatNumber(metrics?.events_ingested)}
            icon={<Database size={18} aria-hidden="true" />}
          />
          <StatCard
            label="Open cases"
            value={formatNumber(metrics?.cases_open)}
            hint={`${formatNumber(metrics?.cases_closed)} closed`}
            icon={<CheckCircle size={18} aria-hidden="true" />}
          />
          <StatCard
            label="Dead letters"
            value={formatNumber(metrics?.dead_letter_depth)}
            icon={<WarningOctagon size={18} aria-hidden="true" />}
            tone={metrics?.dead_letter_depth ? "danger" : "neutral"}
          />
          <StatCard
            label="Watermark age"
            value={formatDuration(metrics?.watermark_age_seconds)}
            icon={<Clock size={18} aria-hidden="true" />}
          />
        </div>
      </Section>

      <Section title="Audit entries" description="Append-only entries in sequence order.">
        {entriesQuery.isError ? (
          <SectionError
            section="Audit entries"
            error={entriesQuery.error}
            onRetry={() => void entriesQuery.refetch()}
          />
        ) : null}
        {!entriesQuery.isError && entries.length === 0 ? (
          <EmptyState title="No audit entries yet" description="Entries appear as the system records decisions and operations." />
        ) : null}
        {entries.length ? (
          <TableWrap label="Audit entries">
            <Table caption="Audit entries">
              <THead>
                <tr>
                  <Th>Seq</Th>
                  <Th>Event</Th>
                  <Th>Role</Th>
                  <Th>Hash</Th>
                  <Th>Occurred</Th>
                </tr>
              </THead>
              <TBody>
                {entries.map((entry) => (
                  <tr key={entry.seq} className="hover:bg-raised/50">
                    <Td className="font-mono text-xs tabular-nums">{entry.seq}</Td>
                    <Td className="font-mono text-xs">{entry.event_type}</Td>
                    <Td className="text-xs text-muted">{entry.actor_role}</Td>
                    <Td>
                      <HashValue value={entry.entry_hash} label="entry hash" />
                    </Td>
                    <Td>
                      <div className="flex flex-col gap-0.5">
                        <RelativeTime value={entry.occurred_at} className="text-xs text-muted" />
                        <Timestamp value={entry.occurred_at} className="text-[11px] text-muted" />
                      </div>
                    </Td>
                  </tr>
                ))}
              </TBody>
            </Table>
          </TableWrap>
        ) : null}
      </Section>
    </div>
  );
}
