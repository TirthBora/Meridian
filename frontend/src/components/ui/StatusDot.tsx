import React from "react";
import { clsx } from "clsx";

export type StatusTone =
  | "ready"
  | "running"
  | "completed"
  | "approved"
  | "busy"
  | "paused"
  | "pending"
  | "degraded"
  | "changes_requested"
  | "failed"
  | "unavailable"
  | "rejected"
  | "cancelled"
  | "skipped"
  | "queued"
  | "reviewing"
  | "waiting_for_approval"
  | "interrupted"
  | "idle"
  | "error"
  | "neutral";

const TONE_CLASSES: Record<StatusTone, string> = {
  ready: "bg-zinc-100",
  completed: "bg-zinc-100",
  approved: "bg-zinc-100",
  running: "bg-zinc-100 animate-pulse",
  busy: "bg-zinc-300 animate-pulse",
  paused: "bg-zinc-400",
  pending: "bg-zinc-500",
  degraded: "bg-zinc-400",
  changes_requested: "bg-zinc-300",
  failed: "bg-zinc-600 ring-1 ring-zinc-300",
  unavailable: "bg-zinc-700",
  rejected: "bg-zinc-600 ring-1 ring-zinc-300",
  cancelled: "bg-zinc-600",
  skipped: "bg-zinc-700",
  queued: "bg-zinc-400 animate-pulse",
  reviewing: "bg-zinc-200 animate-pulse",
  waiting_for_approval: "bg-zinc-200 ring-2 ring-zinc-400",
  interrupted: "bg-zinc-600 ring-1 ring-zinc-400",
  idle: "bg-zinc-300",
  error: "bg-zinc-600 ring-1 ring-zinc-300",
  neutral: "bg-zinc-500",
};

export interface StatusDotProps {
  status: StatusTone | string;
  className?: string;
  label?: string;
}

export function StatusDot({ status, className, label }: StatusDotProps) {
  const toneClass =
    TONE_CLASSES[status as StatusTone] ?? TONE_CLASSES.neutral;

  return (
    <span
      className={clsx("inline-flex items-center gap-2", className)}
      title={label ?? status}
    >
      <span
        aria-hidden="true"
        className={clsx("inline-block h-2 w-2 rounded-full", toneClass)}
      />
      {label ? (
        <span className="font-mono text-xs text-muted">{label}</span>
      ) : null}
    </span>
  );
}
