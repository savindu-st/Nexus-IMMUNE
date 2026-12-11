import {
  CheckCircle,
  Info,
  Warning,
  WarningOctagon,
} from "@phosphor-icons/react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

type Tone = "info" | "success" | "warning" | "danger";

const TONES: Record<Tone, { box: string; icon: ReactNode }> = {
  info: {
    box: "border-info/30 bg-info-surface text-info",
    icon: <Info size={18} weight="fill" />,
  },
  success: {
    box: "border-success/30 bg-success-surface text-success",
    icon: <CheckCircle size={18} weight="fill" />,
  },
  warning: {
    box: "border-warning/30 bg-warning-surface text-warning",
    icon: <Warning size={18} weight="fill" />,
  },
  danger: {
    box: "border-danger/30 bg-danger-surface text-danger",
    icon: <WarningOctagon size={18} weight="fill" />,
  },
};

export function Banner({
  tone,
  title,
  children,
  action,
  className,
}: {
  tone: Tone;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  const style = TONES[tone];
  return (
    <div
      role={tone === "danger" ? "alert" : "status"}
      className={cn("flex items-start gap-3 rounded-lg border p-3.5 text-sm", style.box, className)}
    >
      <span aria-hidden="true" className="mt-0.5 shrink-0">
        {style.icon}
      </span>
      <div className="min-w-0 flex-1">
        <p className="font-semibold">{title}</p>
        {children ? <div className="mt-0.5 opacity-90">{children}</div> : null}
      </div>
      {action ? <div className="shrink-0">{action}</div> : null}
    </div>
  );
}
