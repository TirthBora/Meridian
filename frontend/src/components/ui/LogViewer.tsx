"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { clsx } from "clsx";
import type { ExecutionLogEntry } from "@/lib/types";

export interface LogViewerProps {
  logs: ExecutionLogEntry[];
  className?: string;
  maxHeightClass?: string;
  title?: string;
}

export function LogViewer({
  logs,
  className,
  maxHeightClass = "max-h-[420px]",
  title = "EXECUTION LOG STREAM",
}: LogViewerProps) {
  const [filter, setFilter] = useState("");
  const [streamFilter, setStreamFilter] = useState<
    "all" | "stdout" | "stderr" | "system"
  >("all");
  const [autoScroll, setAutoScroll] = useState(true);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const filteredLogs = useMemo(() => {
    const q = filter.trim().toLowerCase();
    return logs.filter((entry) => {
      if (streamFilter !== "all" && entry.stream !== streamFilter) {
        return false;
      }
      if (!q) return true;
      return (
        entry.message.toLowerCase().includes(q) ||
        (entry.agent_id ?? "").toLowerCase().includes(q)
      );
    });
  }, [logs, filter, streamFilter]);

  useEffect(() => {
    if (autoScroll && typeof bottomRef.current?.scrollIntoView === "function") {
      bottomRef.current.scrollIntoView({ behavior: "smooth" });
    }
  }, [filteredLogs.length, autoScroll]);

  return (
    <div
      className={clsx(
        "flex flex-col rounded-lg border border-border bg-background",
        className
      )}
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-surface px-3 py-2">
        <div className="flex items-center gap-2">
          <span className="font-mono text-[11px] font-semibold uppercase tracking-wider text-muted">
            {title}
          </span>
          <span className="rounded bg-zinc-900 px-1.5 py-0.5 font-mono text-[10px] text-muted">
            {filteredLogs.length}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input
            type="text"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Filter logs..."
            aria-label="Filter logs"
            className="h-7 rounded border border-border bg-background px-2 font-mono text-xs text-foreground placeholder:text-subtle focus:border-zinc-500 focus:outline-none"
          />

          <select
            aria-label="Filter stream"
            value={streamFilter}
            onChange={(e) =>
              setStreamFilter(
                e.target.value as "all" | "stdout" | "stderr" | "system"
              )
            }
            className="h-7 rounded border border-border bg-background px-2 font-mono text-xs text-foreground focus:border-zinc-500 focus:outline-none"
          >
            <option value="all">all streams</option>
            <option value="stdout">stdout</option>
            <option value="stderr">stderr</option>
            <option value="system">system</option>
          </select>

          <button
            type="button"
            onClick={() => setAutoScroll((prev) => !prev)}
            className={clsx(
              "h-7 rounded border px-2 font-mono text-[11px] transition-colors",
              autoScroll
                ? "border-zinc-400 bg-zinc-900 text-zinc-100"
                : "border-border bg-background text-muted"
            )}
          >
            {autoScroll ? "autoscroll: on" : "autoscroll: off"}
          </button>
        </div>
      </div>

      <div
        className={clsx(
          "overflow-y-auto p-3 font-mono text-xs leading-relaxed",
          maxHeightClass
        )}
      >
        {filteredLogs.length === 0 ? (
          <div className="py-8 text-center text-subtle">
            Waiting for log output...
          </div>
        ) : (
          <div className="space-y-1">
            {filteredLogs.map((entry) => (
              <div
                key={`${entry.seq}-${entry.timestamp}`}
                className="flex items-start gap-2.5 rounded px-1.5 py-0.5 hover:bg-zinc-900/60"
              >
                <span className="w-8 shrink-0 select-none text-right text-[11px] text-subtle">
                  {entry.seq}
                </span>
                <span
                  className={clsx(
                    "w-14 shrink-0 text-[11px] uppercase",
                    entry.stream === "stderr"
                      ? "text-zinc-200 underline decoration-zinc-600"
                      : entry.stream === "system"
                      ? "text-zinc-400"
                      : "text-subtle"
                  )}
                >
                  {entry.stream}
                </span>
                {entry.agent_id ? (
                  <span className="w-24 shrink-0 truncate text-[11px] text-zinc-300">
                    [{entry.agent_id}]
                  </span>
                ) : null}
                <span className="min-w-0 flex-1 whitespace-pre-wrap break-words text-zinc-100">
                  {entry.message}
                </span>
              </div>
            ))}
            <div ref={bottomRef} />
          </div>
        )}
      </div>
    </div>
  );
}
