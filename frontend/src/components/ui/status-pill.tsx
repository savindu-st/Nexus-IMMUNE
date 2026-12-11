import {
  ArrowsClockwise,
  CheckCircle,
  Circle,
  Clock,
  Funnel,
  PauseCircle,
  PlayCircle,
  Question,
  SealCheck,
  Warning,
  WarningOctagon,
  XCircle,
} from "@phosphor-icons/react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";
import type { CaseStatus } from "@/lib/types";
import {
  scenarioStatusLabel,
  sourceStatusLabel,
  statusLabel,
} from "@/lib/format";

type Tone = "neutral" | "info" | "success" | "warning" | "danger";

const TONES: Record<Tone, string> = {
  neutral: "border-border bg-muted-surface text-foreground",
  info: "border-info/30 bg-info-surface text-info",
  success: "border-success/30 bg-success-surface text-success",
  warning: "border-warning/30 bg-warning-surface text-warning",
  danger: "border-danger/30 bg-danger-surface text-danger",
};

export function Pill({
  tone = "neutral",
  icon,
  children,
  className,
}: {
  tone?: Tone;
  icon?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium",
        TONES[tone],
        className,
      )}
    >
      {icon ? <span aria-hidden="true">{icon}</span> : null}
      {children}
    </span>
  );
}

export function CaseStatusPill({ status }: { status: CaseStatus | string }) {
  const tone: Tone =
    status === "CLOSED_CONFIRMED" || status === "ACTIONED"
      ? "success"
      : status === "AWAITING_APPROVAL"
        ? "warning"
        : status === "EXPIRED"
          ? "danger"
          : status === "OPEN"
            ? "info"
            : "neutral";
  const icon =
    status === "AWAITING_APPROVAL" || status === "EXPIRED" ? (
      <Clock size={12} weight="bold" />
    ) : status === "CLOSED_CONFIRMED" || status === "ACTIONED" ? (
      <CheckCircle size={12} weight="bold" />
    ) : status === "CLOSED_REJECTED" ? (
      <XCircle size={12} weight="bold" />
    ) : status === "SUPERSEDED" ? (
      <ArrowsClockwise size={12} weight="bold" />
    ) : status === "TRIAGED" ? (
      <Funnel size={12} weight="bold" />
    ) : (
      <Circle size={12} weight="bold" />
    );
  return (
    <Pill tone={tone} icon={icon}>
      {statusLabel(status)}
    </Pill>
  );
}

export function BasisPill({ provisional }: { provisional: boolean }) {
  return provisional ? (
    <Pill tone="warning" icon={<Warning size={12} weight="bold" />}>
      Provisional
    </Pill>
  ) : (
    <Pill tone="success" icon={<SealCheck size={12} weight="bold" />}>
      Final
    </Pill>
  );
}

export function SourceStatusPill({ status }: { status: string }) {
  const tone: Tone =
    status === "HEALTHY" ? "success" : status === "SLOW" ? "warning" : status === "DATA_GAP" ? "danger" : "neutral";
  const icon =
    status === "HEALTHY" ? (
      <CheckCircle size={12} weight="bold" />
    ) : status === "SLOW" ? (
      <Warning size={12} weight="bold" />
    ) : status === "DATA_GAP" ? (
      <WarningOctagon size={12} weight="bold" />
    ) : (
      <Question size={12} weight="bold" />
    );
  return (
    <Pill tone={tone} icon={icon}>
      {sourceStatusLabel(status)}
    </Pill>
  );
}

export function ScenarioStatusPill({ status }: { status: string }) {
  const tone: Tone =
    status === "completed"
      ? "success"
      : status === "running"
        ? "info"
        : status === "paused"
          ? "warning"
          : status === "failed"
            ? "danger"
            : "neutral";
  const icon =
    status === "running" ? (
      <PlayCircle size={12} weight="bold" />
    ) : status === "paused" ? (
      <PauseCircle size={12} weight="bold" />
    ) : status === "completed" ? (
      <CheckCircle size={12} weight="bold" />
    ) : status === "failed" ? (
      <XCircle size={12} weight="bold" />
    ) : (
      <Circle size={12} weight="bold" />
    );
  return (
    <Pill tone={tone} icon={icon}>
      {scenarioStatusLabel(status)}
    </Pill>
  );
}
