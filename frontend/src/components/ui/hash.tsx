import { Copy, Check } from "@phosphor-icons/react";
import { useEffect, useState } from "react";

import { shortHash } from "@/lib/format";
import { cn } from "@/lib/utils";

export function CopyButton({
  value,
  label,
  className,
}: {
  value: string;
  label: string;
  className?: string;
}) {
  const [status, setStatus] = useState<"idle" | "copied" | "failed">("idle");

  useEffect(() => {
    if (status === "idle") return;
    const timer = window.setTimeout(() => setStatus("idle"), 1_800);
    return () => window.clearTimeout(timer);
  }, [status]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setStatus("copied");
    } catch {
      setStatus("failed");
    }
  }

  return (
    <button
      type="button"
      onClick={() => void copy()}
      aria-label={label}
      title={label}
      className={cn(
        "inline-flex size-7 items-center justify-center rounded-md text-muted transition-colors hover:bg-raised hover:text-foreground",
        className,
      )}
    >
      {status === "copied" ? (
        <Check size={14} weight="bold" aria-hidden="true" />
      ) : (
        <Copy size={14} aria-hidden="true" />
      )}
      <span className="sr-only" aria-live="polite">
        {status === "copied" ? "Copied" : status === "failed" ? "Copy failed" : ""}
      </span>
    </button>
  );
}

export function HashValue({
  value,
  prefix = 12,
  label = "hash",
}: {
  value: string | null | undefined;
  prefix?: number;
  label?: string;
}) {
  if (!value) return <span className="text-muted">—</span>;
  return (
    <span className="inline-flex max-w-full flex-wrap items-center gap-x-2 gap-y-1">
      <code className="rounded bg-inset px-1.5 py-0.5 font-mono text-xs text-foreground">
        {shortHash(value, prefix)}
      </code>
      {value.length > prefix ? (
        <details className="inline-block max-w-full">
          <summary className="cursor-pointer text-xs font-medium text-accent">
            Full {label}
          </summary>
          <code className="mt-1 block break-all rounded bg-inset p-2 font-mono text-xs text-foreground">
            {value}
          </code>
        </details>
      ) : null}
      <CopyButton value={value} label={`Copy ${label}`} />
    </span>
  );
}
