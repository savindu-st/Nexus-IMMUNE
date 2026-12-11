import { Compass } from "@phosphor-icons/react";
import { Link } from "react-router-dom";

import { buttonStyles } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { usePageTitle } from "@/hooks/use-run-id";

export function NotFoundPage() {
  usePageTitle("Not found");
  return (
    <div className="mx-auto max-w-xl space-y-6 py-12">
      <PageHeader
        title="Not found"
        description="That page does not exist. Return to the case queue to continue."
      />
      <EmptyState
        icon={<Compass size={22} />}
        title="Nothing here"
        action={
          <Link to="/" className={buttonStyles({ variant: "primary" })}>
            Back to queue
          </Link>
        }
      />
    </div>
  );
}
