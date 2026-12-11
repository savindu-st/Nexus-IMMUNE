import { Tray } from "@phosphor-icons/react";
import type { ReactNode } from "react";

export function EmptyState({
  icon,
  title,
  description,
  action,
  className,
}: {
  icon?: ReactNode;
  title: string;
  description?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div className={className ?? "rounded-lg border border-dashed border-border bg-surface px-6 py-10 text-center"}>
      <div className="mx-auto flex size-10 items-center justify-center rounded-full bg-muted-surface text-muted">
        <span aria-hidden="true">{icon ?? <Tray size={20} />}</span>
      </div>
      <h2 className="mt-3 text-sm font-semibold text-foreground">{title}</h2>
      {description ? <div className="mx-auto mt-1 max-w-md text-sm text-muted">{description}</div> : null}
      {action ? <div className="mt-4 flex justify-center">{action}</div> : null}
    </div>
  );
}
