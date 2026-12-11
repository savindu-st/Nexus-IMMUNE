import type { InputHTMLAttributes, ReactNode, SelectHTMLAttributes } from "react";

import { cn } from "@/lib/utils";

export function fieldStyles(className?: string): string {
  return cn(
    "rounded-md border border-border-strong bg-inset text-foreground",
    "placeholder:text-muted/70 focus-visible:border-accent",
    "disabled:cursor-not-allowed disabled:opacity-50",
    className,
  );
}

export function Field({
  label,
  htmlFor,
  hint,
  children,
  className,
}: {
  label: string;
  htmlFor: string;
  hint?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("min-w-0", className)}>
      <label htmlFor={htmlFor} className="block text-xs font-medium text-muted">
        {label}
      </label>
      <div className="mt-1">{children}</div>
      {hint ? <p className="mt-1 text-xs text-muted">{hint}</p> : null}
    </div>
  );
}

export function TextInput({ className, ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return <input className={fieldStyles(cn("h-9 w-full px-2.5 text-sm", className))} {...props} />;
}

export function SelectInput({ className, ...props }: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select className={fieldStyles(cn("h-9 w-full px-2 text-sm", className))} {...props} />;
}
