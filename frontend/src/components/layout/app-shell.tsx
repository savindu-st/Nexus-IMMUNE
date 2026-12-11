import {
  ArrowClockwise,
  Brain,
  Files,
  PlayCircle,
  ShieldCheck,
  SquaresFour,
} from "@phosphor-icons/react";
import { useIsFetching, useQueryClient } from "@tanstack/react-query";
import { Suspense, useState, type ReactNode } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";

import { ErrorState } from "@/components/ui/error-state";
import { Pill } from "@/components/ui/status-pill";
import { PageSkeleton, Skeleton } from "@/components/ui/loading";
import { RunSwitcher } from "@/components/ui/run-switcher";
import { ThemeToggle } from "@/components/ui/theme-toggle";
import { formatTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { withRun, useRunId } from "@/hooks/use-run-id";
import { useSessionContext } from "@/providers/session-provider";

const NAV = [
  { to: "/", label: "Queue", icon: SquaresFour, end: true, demoOnly: false },
  { to: "/plans", label: "Plans", icon: Files, end: false, demoOnly: false },
  { to: "/learning", label: "Learning", icon: Brain, end: false, demoOnly: false },
  { to: "/audit", label: "Audit", icon: ShieldCheck, end: false, demoOnly: false },
  { to: "/scenarios", label: "Scenarios", icon: PlayCircle, end: false, demoOnly: true },
] as const;

function navClass(active: boolean): string {
  return cn(
    "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm font-medium transition-colors",
    active
      ? "bg-raised text-foreground shadow-[inset_2px_0_0_var(--accent)]"
      : "text-muted hover:bg-raised/70 hover:text-foreground",
  );
}

function Brand() {
  return (
    <div className="flex items-center gap-2.5">
      <span className="flex size-9 items-center justify-center rounded-lg border border-accent/30 bg-info-surface text-accent">
        <ShieldCheck size={20} weight="duotone" aria-hidden="true" />
      </span>
      <span>
        <span className="block text-sm font-semibold tracking-[0.16em] text-foreground">
          IMMUNE
        </span>
        <span className="block text-[10px] font-medium tracking-[0.14em] text-muted">
          OPERATOR CONSOLE
        </span>
      </span>
    </div>
  );
}

function NavItems({
  runId,
  demoMode,
  className,
}: {
  runId: string;
  demoMode: boolean;
  className?: string;
}) {
  const location = useLocation();
  return (
    <nav aria-label="Primary" className={className}>
      {NAV.filter((item) => !item.demoOnly || demoMode).map((item) => {
        const active = item.to === "/"
          ? location.pathname === "/" || location.pathname.startsWith("/cases")
          : location.pathname.startsWith(item.to);
        const Icon = item.icon;
        return (
          <NavLink
            key={item.to}
            to={withRun(item.to, runId)}
            end={item.end}
            className={() => navClass(active)}
            aria-current={active ? "page" : undefined}
          >
            <Icon size={17} weight={active ? "duotone" : "regular"} aria-hidden="true" />
            {item.label}
          </NavLink>
        );
      })}
    </nav>
  );
}

function RefreshControl() {
  const queryClient = useQueryClient();
  const fetching = useIsFetching();
  const [lastRefreshed, setLastRefreshed] = useState(() => new Date());
  const [refreshing, setRefreshing] = useState(false);

  async function refresh() {
    setRefreshing(true);
    try {
      await queryClient.invalidateQueries();
      setLastRefreshed(new Date());
    } finally {
      setRefreshing(false);
    }
  }

  const busy = refreshing || fetching > 0;
  return (
    <div className="flex items-center gap-2">
      <span className="hidden text-xs text-muted sm:inline" aria-live="polite">
        {busy ? "Refreshing…" : `Updated ${formatTime(lastRefreshed.toISOString()).slice(11, 19)} UTC`}
      </span>
      <button
        type="button"
        onClick={() => void refresh()}
        aria-label="Refresh data"
        title="Refresh data"
        className="inline-flex size-8 items-center justify-center rounded-md text-muted transition-colors hover:bg-raised hover:text-foreground"
      >
        <ArrowClockwise
          size={16}
          aria-hidden="true"
          className={cn(busy && "animate-spin motion-reduce:animate-none")}
        />
      </button>
    </div>
  );
}

function ShellFrame({
  runId,
  demoMode,
  env,
  children,
}: {
  runId: string;
  demoMode: boolean;
  env: string;
  children: ReactNode;
}) {
  return (
    <div className="min-h-screen bg-background">
      <a className="skip-link" href="#main">
        Skip to content
      </a>

      <aside className="fixed inset-y-0 left-0 z-40 hidden w-60 flex-col border-r border-border bg-surface px-3 py-4 lg:flex">
        <div className="px-2">
          <Brand />
        </div>
        <NavItems runId={runId} demoMode={demoMode} className="mt-7 flex flex-col gap-1" />
        <div className="mt-auto space-y-4 border-t border-border pt-4">
          <div className="flex items-center justify-between px-1">
            <Pill tone={demoMode ? "warning" : "neutral"}>
              {demoMode ? "Demo" : "Pilot"}
            </Pill>
            <ThemeToggle />
          </div>
          <div className="px-1">
            <RunSwitcher runId={runId} id="run-switcher-sidebar" />
            <p className="mt-3 text-[11px] leading-relaxed text-muted">
              Read-only console. API-driven. No stock changes.
            </p>
            <p className="mt-1 font-mono text-[10px] text-muted">env: {env}</p>
          </div>
        </div>
      </aside>

      <div className="lg:pl-60">
        <header className="sticky top-0 z-30 border-b border-border bg-background/95 backdrop-blur">
          <div className="flex h-14 items-center justify-between gap-3 px-4 sm:px-6 lg:px-8">
            <div className="flex min-w-0 items-center gap-3 lg:hidden">
              <Brand />
            </div>
            <div className="hidden min-w-0 items-center gap-2 text-xs text-muted lg:flex">
              <span className="font-mono text-foreground">{runId || "no run selected"}</span>
              <span aria-hidden="true">·</span>
              <span>read-only</span>
            </div>
            <div className="flex items-center gap-1">
              <RefreshControl />
              <span className="lg:hidden">
                <ThemeToggle />
              </span>
            </div>
          </div>
          <div className="border-t border-border px-3 py-2 lg:hidden">
            <NavItems
              runId={runId}
              demoMode={demoMode}
              className="flex flex-wrap gap-1"
            />
            <div className="mt-2 border-t border-border pt-2">
              <RunSwitcher runId={runId} id="run-switcher-mobile" />
            </div>
          </div>
        </header>

        <main id="main" className="mx-auto w-full max-w-[100rem] px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
          <Suspense fallback={<PageSkeleton />}>{children}</Suspense>
        </main>

        <footer className="mx-auto flex w-full max-w-[100rem] flex-col gap-1 px-4 pb-8 pt-4 text-[11px] text-muted sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
          <span>IMMUNE · read-only console · API-driven · no stock changes</span>
          <span className="font-mono">run: {runId || "—"}</span>
        </footer>
      </div>
    </div>
  );
}

function BootstrapScreen() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-background p-6">
      <div className="w-full max-w-sm space-y-4" role="status" aria-label="Connecting to the Query API">
        <Brand />
        <Skeleton className="h-4 w-40" />
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-10 w-full" />
        <p className="text-xs text-muted">Connecting to the Query API…</p>
      </div>
    </div>
  );
}

export function AppShell() {
  const { session, isLoading, error, refetch } = useSessionContext();
  const runId = useRunId();

  if (isLoading) return <BootstrapScreen />;
  if (error || !session) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-background p-6">
        <div className="w-full max-w-lg space-y-4">
          <Brand />
          <h1 className="text-lg font-semibold text-foreground">Console unavailable</h1>
          <ErrorState error={error} onRetry={refetch} />
        </div>
      </div>
    );
  }

  return (
    <ShellFrame runId={runId || session.run_id} demoMode={session.demo_mode} env={session.env}>
      <Outlet />
    </ShellFrame>
  );
}
