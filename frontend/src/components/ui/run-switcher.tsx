import { ArrowRight } from "@phosphor-icons/react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { fieldStyles } from "@/components/ui/field";

export function RunSwitcher({ runId, id = "run-switcher" }: { runId: string; id?: string }) {
  return <RunSwitcherForm key={runId} runId={runId} id={id} />;
}

function RunSwitcherForm({ runId, id }: { runId: string; id: string }) {
  const navigate = useNavigate();
  const [value, setValue] = useState(runId);

  return (
    <form
      className="space-y-1.5"
      onSubmit={(event) => {
        event.preventDefault();
        const next = value.trim();
        navigate(next ? `/?run_id=${encodeURIComponent(next)}` : "/");
      }}
    >
      <label htmlFor={id} className="text-[11px] font-medium text-muted">
        Run
      </label>
      <div className="flex gap-1.5">
        <input
          id={id}
          name="run_id"
          value={value}
          onChange={(event) => setValue(event.target.value)}
          className={fieldStyles("h-8 min-w-0 flex-1 px-2 text-xs")}
          autoComplete="off"
          spellCheck={false}
        />
        <Button type="submit" size="sm" variant="secondary" aria-label="Switch run">
          <ArrowRight size={14} aria-hidden="true" />
        </Button>
      </div>
    </form>
  );
}
