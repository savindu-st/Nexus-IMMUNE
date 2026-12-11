import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

export function Fact({
  label,
  children,
  mono = false,
  className,
}: {
  label: string;
  children: ReactNode;
  mono?: boolean;
  className?: string;
}) {
  return (
    <div className={cn("min-w-0", className)}>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className={cn("mt-0.5 break-words text-sm text-foreground", mono && "font-mono text-xs")}>
        {children}
      </dd>
    </div>
  );
}

export function FactGrid({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
}) {
  return <dl className={cn("grid gap-4 sm:grid-cols-2 xl:grid-cols-3", className)}>{children}</dl>;
}
