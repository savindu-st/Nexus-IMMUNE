import { Brain, ChartLineUp, CheckCircle, Clock, Flask } from "@phosphor-icons/react";
import { Link } from "react-router-dom";

import { Banner } from "@/components/ui/banner";
import { Card, CardContent, CardHeader, CardTitle, StatCard } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { Meter } from "@/components/ui/meter";
import { PageSkeleton } from "@/components/ui/loading";
import { PageHeader, Section } from "@/components/ui/page-header";
import { Pill } from "@/components/ui/status-pill";
import { Table, TableWrap, TBody, Td, Th, THead } from "@/components/ui/table";
import {
  actionLabel,
  formatDecimal,
  formatNumber,
  formatPercent,
  humanize,
  shortHash,
} from "@/lib/format";
import { useLearning } from "@/lib/queries";
import { usePageTitle, useRunId, withRun } from "@/hooks/use-run-id";

function promotedLabel(values: unknown[] | undefined): string {
  if (!values?.length) return "—";
  return values.map((value) => String(value)).join(", ");
}

export function LearningPage() {
  usePageTitle("Learning");
  const runId = useRunId();
  const reportQuery = useLearning(runId);
  const report = reportQuery.data;

  if (reportQuery.isPending) return <PageSkeleton label="Loading learning report" />;
  if (reportQuery.isError) {
    return <ErrorState error={reportQuery.error} onRetry={() => void reportQuery.refetch()} />;
  }
  if (!report) return null;

  const audit = report.audit ?? undefined;
  const coverage = audit?.coverage;
  const ipw = audit?.ipw;
  const fitness = report.fitness ?? [];
  const memory = report.memory ?? [];
  const checkpoints = report.checkpoints ?? [];

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={
          <span>
            Run <span className="font-mono text-foreground">{runId || "—"}</span>
          </span>
        }
        title="Learning and fitness"
        description="Labels, signature memory, checkpoints and audit coverage. This panel shows plumbing, not a lift claim."
        actions={
          <Link to={withRun("/", runId)} className="text-xs font-medium text-accent hover:underline">
            Back to queue
          </Link>
        }
      />

      <div className="flex flex-wrap items-center gap-2">
        <Pill tone={report.mode === "learning" ? "success" : "neutral"}>Mode: {humanize(report.mode)}</Pill>
        <Pill tone="warning">Exploratory</Pill>
        <Pill tone="neutral">Policy {report.policy_version ?? "—"}</Pill>
      </div>

      <Banner tone="info" title="The learning holdout remains sealed">
        Learning-on and frozen arms were identical by construction in Phases 6/7. This panel
        shows plumbing, not learning lift.
      </Banner>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Labelled credits"
          value={formatNumber(report.censoring?.labelled)}
          hint="Outcome labels applied"
          icon={<CheckCircle size={18} aria-hidden="true" />}
          tone="success"
        />
        <StatCard
          label="Censored"
          value={formatNumber(report.censoring?.censored)}
          hint="No outcome before the boundary"
          icon={<Clock size={18} aria-hidden="true" />}
          tone="neutral"
        />
        <StatCard
          label="Open cases"
          value={formatNumber(report.censoring?.open_cases)}
          hint="Still in flight"
          icon={<Brain size={18} aria-hidden="true" />}
          tone="info"
        />
        <StatCard
          label="Audit coverage"
          value={coverage ? formatPercent(coverage.coverage) : "—"}
          hint={
            coverage
              ? `${formatNumber(coverage.completed)} of ${formatNumber(coverage.planned)}`
              : "No audit shift selected"
          }
          icon={<Flask size={18} aria-hidden="true" />}
          tone="neutral"
        />
      </div>

      <Section title="Fitness" description="Count and cost fitness by family. Empty means no labels yet.">
        {fitness.length === 0 ? (
          <EmptyState
            icon={<ChartLineUp size={20} />}
            title="No labels applied yet"
            description="The plumbing is visible; this is not a learning-lift claim."
          />
        ) : (
          <TableWrap label="Learning fitness by family">
            <Table caption="Learning fitness by family">
              <THead>
                <tr>
                  <Th>Family</Th>
                  <Th>Artifact</Th>
                  <Th className="text-right">TP</Th>
                  <Th className="text-right">FP</Th>
                  <Th className="text-right">Excluded</Th>
                  <Th>Count fitness</Th>
                  <Th>Cost fitness</Th>
                </tr>
              </THead>
              <TBody>
                {fitness.map((row, index) => (
                  <tr key={`${row.family ?? "family"}-${index}`}>
                    <Td className="font-mono text-xs">{row.family ?? "—"}</Td>
                    <Td>
                      <span className="font-mono text-[11px] text-muted">
                        {shortHash(row.artifact_id, 12)}
                      </span>
                    </Td>
                    <Td className="text-right font-mono text-xs tabular-nums">{row.tp ?? 0}</Td>
                    <Td className="text-right font-mono text-xs tabular-nums">{row.fp ?? 0}</Td>
                    <Td className="text-right font-mono text-xs tabular-nums">{row.excluded ?? 0}</Td>
                    <Td className="min-w-36">
                      <Meter
                        value={Number(row.fitness ?? 0)}
                        max={1}
                        label="count fitness"
                        valueLabel={formatDecimal(row.fitness, 3)}
                        tone="accent"
                      />
                    </Td>
                    <Td className="min-w-36">
                      <Meter
                        value={Number(row.cost_fitness ?? 0)}
                        max={1}
                        label="cost fitness"
                        valueLabel={formatDecimal(row.cost_fitness, 3)}
                        tone="success"
                      />
                    </Td>
                  </tr>
                ))}
              </TBody>
            </Table>
          </TableWrap>
        )}
      </Section>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Signature memory</CardTitle>
            <Pill tone="neutral">{memory.length}</Pill>
          </CardHeader>
          <CardContent>
            {memory.length === 0 ? (
              <p className="text-sm text-muted">No recurrence recorded.</p>
            ) : (
              <TableWrap label="Signature memory">
                <Table caption="Signature memory">
                  <THead>
                    <tr>
                      <Th>Archetype</Th>
                      <Th>Detector</Th>
                      <Th>Zone</Th>
                      <Th className="text-right">Hits</Th>
                      <Th className="text-right">Uplift</Th>
                      <Th>Prefill</Th>
                    </tr>
                  </THead>
                  <TBody>
                    {memory.map((row, index) => (
                      <tr key={`${row.archetype_family ?? "memory"}-${index}`}>
                        <Td className="font-mono text-xs">{row.archetype_family ?? "—"}</Td>
                        <Td className="text-xs">{row.detector_family ?? "—"}</Td>
                        <Td className="font-mono text-xs">{row.zone_key ?? "—"}</Td>
                        <Td className="text-right font-mono text-xs tabular-nums">{row.hit_count ?? 0}</Td>
                        <Td className="text-right font-mono text-xs tabular-nums">
                          {formatDecimal(row.severity_uplift, 3)}
                        </Td>
                        <Td className="text-xs">{actionLabel(row.prefill_action)}</Td>
                      </tr>
                    ))}
                  </TBody>
                </Table>
              </TableWrap>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Checkpoints</CardTitle>
            <Pill tone="neutral">{checkpoints.length}</Pill>
          </CardHeader>
          <CardContent>
            {checkpoints.length === 0 ? (
              <p className="text-sm text-muted">No checkpoint crossed yet.</p>
            ) : (
              <TableWrap label="Learning checkpoints">
                <Table caption="Learning checkpoints">
                  <THead>
                    <tr>
                      <Th>Checkpoint</Th>
                      <Th className="text-right">Day</Th>
                      <Th>Status</Th>
                      <Th className="text-right">Candidates</Th>
                      <Th>Promoted</Th>
                    </tr>
                  </THead>
                  <TBody>
                    {checkpoints.map((row, index) => (
                      <tr key={`${row.checkpoint_id ?? "checkpoint"}-${index}`}>
                        <Td className="font-mono text-xs">{shortHash(row.checkpoint_id, 8)}</Td>
                        <Td className="text-right font-mono text-xs tabular-nums">
                          {row.simulated_day ?? "—"}
                        </Td>
                        <Td>
                          <Pill tone={row.status === "promoted" ? "success" : "neutral"}>
                            {humanize(row.status)}
                          </Pill>
                        </Td>
                        <Td className="text-right font-mono text-xs tabular-nums">
                          {row.candidates_evaluated ?? 0}
                        </Td>
                        <Td className="max-w-[12rem] truncate text-xs">
                          {promotedLabel(row.summary?.promoted)}
                        </Td>
                      </tr>
                    ))}
                  </TBody>
                </Table>
              </TableWrap>
            )}
          </CardContent>
        </Card>
      </div>

      <Section title="Labels, censoring and random audits">
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>Labels and censoring</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-wrap gap-6 text-sm">
              <div>
                <p className="text-xs text-muted">Open cases</p>
                <p className="font-mono text-lg text-foreground">{formatNumber(report.censoring?.open_cases)}</p>
              </div>
              <div>
                <p className="text-xs text-muted">Censored</p>
                <p className="font-mono text-lg text-foreground">{formatNumber(report.censoring?.censored)}</p>
              </div>
              <div>
                <p className="text-xs text-muted">Labelled credits</p>
                <p className="font-mono text-lg text-foreground">{formatNumber(report.censoring?.labelled)}</p>
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Random audits</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              {!audit ? (
                <p className="text-muted">No audit shift selected.</p>
              ) : (
                <>
                  <p className="text-muted">
                    Planned <span className="font-mono text-foreground">{formatNumber(coverage?.planned)}</span> ·
                    completed <span className="font-mono text-foreground">{formatNumber(coverage?.completed)}</span> ·
                    coverage <span className="font-mono text-foreground">{formatPercent(coverage?.coverage)}</span>
                  </p>
                  <p className="text-muted">
                    IPW recall <span className="font-mono text-foreground">{formatDecimal(ipw?.recall, 3)}</span>{" "}
                    [{formatDecimal(ipw?.recall_lower, 3)}–{formatDecimal(ipw?.recall_upper, 3)}]
                  </p>
                </>
              )}
            </CardContent>
          </Card>
        </div>
      </Section>

      <Card>
        <CardHeader>
          <CardTitle as="h2">Report metadata</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-6 text-xs text-muted">
          <span>
            Policy <span className="font-mono text-foreground">{report.policy_version ?? "—"}</span>
          </span>
          <span>
            Config hash <span className="font-mono text-foreground">{shortHash(report.config_hash, 16)}</span>
          </span>
        </CardContent>
      </Card>
    </div>
  );
}
