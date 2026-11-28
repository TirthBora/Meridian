import React from "react";
import { clsx } from "clsx";

export type BadgeVariant = "default" | "solid" | "outline" | "muted" | "danger";

const VARIANT_CLASSES: Record<BadgeVariant, string> = {
  default: "border border-border bg-zinc-900 text-zinc-200",
  solid: "border border-zinc-200 bg-zinc-100 text-zinc-950 font-semibold",
  outline: "border border-border-strong bg-transparent text-zinc-300",
  muted: "border border-border bg-background text-muted",
  danger: "border border-zinc-500 bg-zinc-900 text-zinc-100 underline decoration-zinc-500",
};

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  variant?: BadgeVariant;
}

export function Badge({
  variant = "default",
  className,
  children,
  ...props
}: BadgeProps) {
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1 rounded px-2 py-0.5 font-mono text-[11px] uppercase tracking-wider",
        VARIANT_CLASSES[variant],
        className
      )}
      {...props}
    >
      {children}
    </span>
  );
}
