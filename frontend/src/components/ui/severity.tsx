import { formatDecimal, severityLevel } from "@/lib/format";
import { cn } from "@/lib/utils";

export function SeverityBar({
  value,
  className,
}: {
  value: string | number | null | undefined;
  className?: string;
}) {
  const level = severityLevel(value);
  return (
    <span className={cn("inline-flex items-center gap-2", className)}>
      <span aria-hidden="true" className="flex gap-0.5">
        {Array.from({ length: 5 }, (_, index) => (
          <span
            key={index}
            className={cn(
              "h-1.5 w-2 rounded-sm",
              index < level ? "bg-accent" : "bg-border",
            )}
          />
        ))}
      </span>
      <span className="font-mono text-xs tabular-nums text-foreground">
        {formatDecimal(value, 2)}
      </span>
      <span className="sr-only">severity</span>
    </span>
  );
}
