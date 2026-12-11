import { ArrowClockwise, WarningOctagon } from "@phosphor-icons/react";

import { errorMessage, isApiError } from "@/lib/api";
import { Button } from "./button";

export function ErrorState({
  error,
  title,
  onRetry,
}: {
  error: unknown;
  title?: string;
  onRetry?: () => void;
}) {
  const status = isApiError(error) ? error.status : null;
  const heading =
    title ??
    (status === 404
      ? "Not found"
      : status === 403
        ? "Not allowed"
        : status === 503 || status === 0
          ? "The Query API is unavailable"
          : "This view could not be loaded");
  return (
    <div
      role="alert"
      className="rounded-lg border border-danger/30 bg-danger-surface p-5 text-danger"
    >
      <div className="flex items-start gap-3">
        <WarningOctagon size={20} weight="fill" aria-hidden="true" className="mt-0.5 shrink-0" />
        <div className="min-w-0">
          <h2 className="text-sm font-semibold">{heading}</h2>
          <p className="mt-1 text-sm opacity-90">{errorMessage(error)}</p>
          {onRetry ? (
            <Button variant="secondary" size="sm" className="mt-3" onClick={onRetry}>
              <ArrowClockwise size={14} aria-hidden="true" />
              Try again
            </Button>
          ) : null}
        </div>
      </div>
    </div>
  );
}

export function SectionError({
  error,
  section,
  onRetry,
}: {
  error: unknown;
  section: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="status"
      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-warning/30 bg-warning-surface px-3 py-2 text-xs text-warning"
    >
      <span>
        <strong className="font-semibold">{section} unavailable.</strong>{" "}
        {errorMessage(error)}
      </span>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex items-center gap-1 rounded border border-warning/30 px-2 py-1 font-medium hover:bg-warning/10"
        >
          <ArrowClockwise size={12} aria-hidden="true" />
          Retry
        </button>
      ) : null}
    </div>
  );
}
