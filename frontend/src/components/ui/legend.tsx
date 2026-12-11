export function Legend() {
  return (
    <details className="rounded-lg border border-border bg-surface px-4 py-3">
      <summary className="cursor-pointer text-sm font-medium text-foreground">
        Legend and definitions
      </summary>
      <div className="mt-4 grid gap-4 text-sm sm:grid-cols-2 lg:grid-cols-3">
        <div>
          <p className="text-xs font-semibold text-foreground">Basis</p>
          <p className="mt-1 text-xs text-muted">
            Provisional cases may still change when late events arrive. Final cases are stable.
          </p>
        </div>
        <div>
          <p className="text-xs font-semibold text-foreground">Execution</p>
          <p className="mt-1 text-xs text-muted">
            Shadow records the decision only. Assisted requires a human approval. The console
            never approves.
          </p>
        </div>
        <div>
          <p className="text-xs font-semibold text-foreground">Actions</p>
          <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-2 gap-y-1 text-xs text-muted">
            <dt className="font-mono text-foreground">L1</dt>
            <dd>Observe</dd>
            <dt className="font-mono text-foreground">L2</dt>
            <dd>Count</dd>
            <dt className="font-mono text-foreground">L3</dt>
            <dd>Quarantine</dd>
            <dt className="font-mono text-foreground">L4</dt>
            <dd>Freeze</dd>
          </dl>
        </div>
        <div>
          <p className="text-xs font-semibold text-foreground">Probability</p>
          <p className="mt-1 text-xs text-muted">
            π is the calibrated case probability. It is not a percentage claim on its own.
          </p>
        </div>
        <div>
          <p className="text-xs font-semibold text-foreground">Colour</p>
          <p className="mt-1 text-xs text-muted">
            Status always has an icon and a text label; colour is supplementary.
          </p>
        </div>
        <div>
          <p className="text-xs font-semibold text-foreground">Read-only</p>
          <p className="mt-1 text-xs text-muted">
            Stock-changing decisions remain API/CLI actions with an explicit approver.
          </p>
        </div>
      </div>
    </details>
  );
}
