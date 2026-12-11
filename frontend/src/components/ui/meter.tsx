import { cn } from "@/lib/utils";

export function Meter({
  value,
  max,
  label,
  valueLabel,
  tone = "accent",
  className,
}: {
  value: number;
  max: number;
  label: string;
  valueLabel?: string;
  tone?: "accent" | "success" | "warning" | "danger";
  className?: string;
}) {
  const safeMax = max > 0 ? max : 1;
  const safeValue = Math.max(0, Math.min(safeMax, Number.isFinite(value) ? value : 0));
  const tones = {
    accent: "meter-accent",
    success: "meter-success",
    warning: "meter-warning",
    danger: "meter-danger",
  } as const;
  return (
    <div className={cn("min-w-0", className)}>
      <div className="flex items-baseline justify-between gap-3 text-xs">
        <span className="text-muted">{label}</span>
        <span className="font-mono tabular-nums text-foreground">
          {valueLabel ?? `${safeValue.toFixed(2)} / ${safeMax.toFixed(2)}`}
        </span>
      </div>
      <meter
        min={0}
        max={safeMax}
        value={safeValue}
        aria-label={label}
        className={cn("mt-1 h-2 w-full", tones[tone])}
      />
    </div>
  );
}
