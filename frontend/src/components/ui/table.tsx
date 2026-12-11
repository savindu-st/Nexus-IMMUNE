import type { HTMLAttributes, ReactNode, ThHTMLAttributes } from "react";

import { cn } from "@/lib/utils";

export function TableWrap({
  label,
  children,
  className,
}: {
  label: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className="min-w-0">
      <p className="mb-1 text-right text-[10px] text-muted md:hidden" aria-hidden="true">
        Scroll horizontally →
      </p>
      <div
        role="region"
        aria-label={label}
        tabIndex={0}
        className={cn(
          "overflow-x-auto rounded-lg border border-border bg-surface",
          "focus-visible:outline-none",
          className,
        )}
      >
        {children}
      </div>
    </div>
  );
}

export function Table({
  caption,
  children,
  className,
}: {
  caption: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <table className={cn("w-full min-w-[36rem] border-collapse text-[13px] leading-tight", className)}>
      <caption className="sr-only">{caption}</caption>
      {children}
    </table>
  );
}

export function THead({ children }: { children: ReactNode }) {
  return (
    <thead className="sticky top-0 z-10 bg-raised text-left text-[11px] uppercase tracking-wide text-muted">
      {children}
    </thead>
  );
}

export function TBody({ children }: { children: ReactNode }) {
  return <tbody className="divide-y divide-border">{children}</tbody>;
}

export function Th({
  children,
  className,
  scope = "col",
  ...props
}: ThHTMLAttributes<HTMLTableCellElement>) {
  return (
    <th scope={scope} className={cn("whitespace-nowrap px-3 py-2 font-semibold", className)} {...props}>
      {children}
    </th>
  );
}

export function Td({ className, ...props }: HTMLAttributes<HTMLTableCellElement>) {
  return <td className={cn("px-3 py-2 align-top", className)} {...props} />;
}
