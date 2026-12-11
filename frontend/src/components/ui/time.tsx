import { formatAge, formatTime } from "@/lib/format";

export function Timestamp({
  value,
  className,
}: {
  value: string | null | undefined;
  className?: string;
}) {
  if (!value) return <span className="text-muted">—</span>;
  return (
    <time dateTime={value} title={formatTime(value)} className={className}>
      {formatTime(value)}
    </time>
  );
}

export function RelativeTime({
  value,
  className,
}: {
  value: string | null | undefined;
  className?: string;
}) {
  if (!value) return <span className="text-muted">—</span>;
  return (
    <time dateTime={value} title={formatTime(value)} className={className}>
      {formatAge(value)}
    </time>
  );
}
