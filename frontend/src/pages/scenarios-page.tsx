import {
  ArrowCounterClockwise,
  ArrowRight,
  Pause,
  Play,
  Warning,
} from "@phosphor-icons/react";
import { Link } from "react-router-dom";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { Fact, FactGrid } from "@/components/ui/fact";
import { PageSkeleton } from "@/components/ui/loading";
import { PageHeader } from "@/components/ui/page-header";
import { Pill, ScenarioStatusPill } from "@/components/ui/status-pill";
import { formatNumber, formatSimulatedTime, formatSpeed } from "@/lib/format";
import { useScenarioAction, useScenarios } from "@/lib/queries";
import type { ScenarioAction, ScenarioState } from "@/lib/types";
import { usePageTitle, useRunId, withRun } from "@/hooks/use-run-id";
import { useSessionContext } from "@/providers/session-provider";
import { NotFoundPage } from "./not-found-page";

function ScenarioCard({
  scenario,
  pending,
  onAction,
}: {
  scenario: ScenarioState;
  pending: boolean;
  onAction: (action: ScenarioAction) => void;
}) {
  const definition = scenario.scenario ?? {};
  const name = typeof definition.name === "string" ? definition.name : scenario.scenario_id;
  const canStart = scenario.status === "idle" || scenario.status === "completed" || scenario.status === "failed";
  const canPause = scenario.status === "running";
  const canResume = scenario.status === "paused";

  return (
    <Card aria-busy={pending}>
      <CardHeader>
        <div className="min-w-0">
          <CardTitle as="h2" className="break-words">{name}</CardTitle>
          <p className="mt-1 font-mono text-xs text-muted">{scenario.scenario_id}</p>
        </div>
        <ScenarioStatusPill status={scenario.status} />
      </CardHeader>
      <CardContent className="space-y-4">
        <FactGrid>
          <Fact label="Run" mono>
            {scenario.run_id ?? "—"}
          </Fact>
          <Fact label="Events played" mono>
            {formatNumber(scenario.offset)}
          </Fact>
          <Fact label="Simulated time">
            {formatSimulatedTime(scenario.elapsed_seconds)}
          </Fact>
          <Fact label="Speed" mono>
            {formatSpeed(scenario.speed)}
          </Fact>
          <Fact label="Seed" mono>
            {definition.seed === undefined ? "—" : String(definition.seed)}
          </Fact>
          <Fact label="Days" mono>
            {definition.days === undefined ? "—" : String(definition.days)}
          </Fact>
          <Fact label="Noise profile">{definition.noise_profile ? String(definition.noise_profile) : "—"}</Fact>
        </FactGrid>

        {scenario.last_error ? (
          <Banner tone="danger" title="Last scenario error">
            {scenario.last_error}
          </Banner>
        ) : null}

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="primary"
            size="sm"
            disabled={!canStart || pending}
            onClick={() => onAction("start")}
          >
            <Play size={14} weight="fill" aria-hidden="true" />
            Start
          </Button>
          <Button
            variant="secondary"
            size="sm"
            disabled={!canPause || pending}
            onClick={() => onAction("pause")}
          >
            <Pause size={14} weight="fill" aria-hidden="true" />
            Pause
          </Button>
          <Button
            variant="secondary"
            size="sm"
            disabled={!canResume || pending}
            onClick={() => onAction("resume")}
          >
            <Play size={14} aria-hidden="true" />
            Resume
          </Button>
        </div>

        <details className="rounded-md border border-border bg-inset/60 px-3 py-2">
          <summary className="cursor-pointer text-xs font-medium text-foreground">
            Reset (starts a new run)…
          </summary>
          <div className="mt-3 space-y-2">
            <p className="text-xs text-muted">
              Reset starts a new run and never deletes events or audit rows. This is demo-only.
            </p>
            <Button
              variant="danger"
              size="sm"
              disabled={pending}
              onClick={() => onAction("reset")}
            >
              <ArrowCounterClockwise size={14} aria-hidden="true" />
              Reset scenario
            </Button>
          </div>
        </details>
      </CardContent>
    </Card>
  );
}

export function ScenariosPage() {
  usePageTitle("Demo scenarios");
  const runId = useRunId();
  const { session } = useSessionContext();
  const demoMode = Boolean(session?.demo_mode);
  const scenariosQuery = useScenarios(demoMode);
  const mutation = useScenarioAction();

  if (!demoMode) return <NotFoundPage />;
  if (scenariosQuery.isPending) return <PageSkeleton label="Loading demo scenarios" />;
  if (scenariosQuery.isError) {
    return <ErrorState error={scenariosQuery.error} onRetry={() => void scenariosQuery.refetch()} />;
  }

  const items = scenariosQuery.data?.items ?? [];
  const pendingId = mutation.isPending ? mutation.variables?.scenarioId : null;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={
          <span>
            Run <span className="font-mono text-foreground">{runId || "—"}</span>
          </span>
        }
        title="Demo scenarios"
        description="Play and inspect the deterministic demo scenarios. Reset starts a new run and never deletes events or audit rows."
        actions={
          <Link to={withRun("/", runId)} className="text-xs font-medium text-accent hover:underline">
            Back to queue
            <ArrowRight size={12} className="ml-1 inline" aria-hidden="true" />
          </Link>
        }
      />

      <Banner tone="info" title="Profile A and profile B are separate">
        The Phase 7 profile-B shift finding is not merged into a combined claim. Read each
        profile separately.
      </Banner>

      {mutation.isError ? (
        <Banner tone="danger" title="Scenario action failed">
          {mutation.error instanceof Error ? mutation.error.message : "The request failed."}
        </Banner>
      ) : null}

      {items.length === 0 ? (
        <EmptyState
          title="No scenarios"
          description="The demo catalog is empty. Check the scenario directory and the API health."
        />
      ) : (
        <div className="grid gap-4 xl:grid-cols-2">
          {items.map((scenario) => (
            <ScenarioCard
              key={scenario.scenario_id}
              scenario={scenario}
              pending={pendingId === scenario.scenario_id}
              onAction={(action) => {
                if (!session?.csrf_token) return;
                mutation.mutate({ scenarioId: scenario.scenario_id, action, csrf: session.csrf_token });
              }}
            />
          ))}
        </div>
      )}

      <Card>
        <CardHeader>
          <CardTitle as="h2">What reset does</CardTitle>
          <Pill tone="warning">Demo only</Pill>
        </CardHeader>
        <CardContent className="space-y-2 text-sm text-muted">
          <p className="flex items-start gap-2">
            <Warning size={16} className="mt-0.5 shrink-0 text-warning" aria-hidden="true" />
            Every mutation is audited and idempotent. Reset begins a new run; it does not delete
            events or audit rows.
          </p>
          <p>
            The browser never receives the demo admin token. The BFF adds the admin role and
            verifies the CSRF token on the server.
          </p>
          <p className="text-xs">No approver identity is rendered or stored in the browser.</p>
        </CardContent>
      </Card>
    </div>
  );
}
