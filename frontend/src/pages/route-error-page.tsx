import { WarningOctagon } from "@phosphor-icons/react";
import { isRouteErrorResponse, Link, useRouteError } from "react-router-dom";

import { buttonStyles } from "@/components/ui/button";

export function RouteErrorPage() {
  const error = useRouteError();
  const status = isRouteErrorResponse(error) ? error.status : null;
  const message =
    isRouteErrorResponse(error) && error.statusText
      ? error.statusText
      : error instanceof Error
        ? error.message
        : "The page could not be rendered.";
  return (
    <div className="flex min-h-screen items-center justify-center bg-background p-6">
      <div className="w-full max-w-lg rounded-lg border border-danger/30 bg-danger-surface p-6 text-danger">
        <div className="flex items-start gap-3">
          <WarningOctagon size={22} weight="fill" aria-hidden="true" className="mt-0.5" />
          <div>
            <h1 className="text-lg font-semibold">
              {status ? `Error ${status}` : "Something went wrong"}
            </h1>
            <p className="mt-1 text-sm opacity-90">{message}</p>
            <Link to="/" className={buttonStyles({ variant: "secondary", size: "sm", className: "mt-4" })}>
              Back to queue
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
