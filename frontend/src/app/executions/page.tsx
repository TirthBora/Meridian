"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { AppShell } from "@/components/layout/AppShell";
import { Card } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { ApiError, meridianApi } from "@/lib/api";
import {
  formatDurationMs,
  formatTimestamp,
  truncateId,
} from "@/lib/formatters";
import type { ExecutionMode, ExecutionStatus, ExecutionSummary } from "@/lib/types";

export default function ExecutionsPage() {
  const [executions, setExecutions] = useState<ExecutionSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<ExecutionStatus | "all">(
    "all"
  );
  const [modeFilter, setModeFilter] = useState<ExecutionMode | "all">("all");

  const loadExecutions = async () => {
    try {
      setLoading(true);
      setError(null);
      const params: {
        status?: ExecutionStatus;
        mode?: ExecutionMode;
        limit: number;
      } = { limit: 50 };

      if (statusFilter !== "all") params.status = statusFilter;
      if (modeFilter !== "all") params.mode = modeFilter;

      const res = await meridianApi.listExecutions(params);
      setExecutions(res.executions);
      setTotal(res.total);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Failed to load execution runs."
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadExecutions();
  }, [statusFilter, modeFilter]);

  return (
    <AppShell title="Executions">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold tracking-tight text-foreground">
            Execution Orchestration Runs
          </h2>
          <p className="text-xs text-muted">
            Track runs across single, parallel, pipeline, cross-review, and consensus modes.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link href="/workspace">
            <Button variant="primary">New Execution</Button>
          </Link>
          <Button variant="secondary" onClick={loadExecutions} disabled={loading}>
            {loading ? "Loading..." : "Refresh"}
          </Button>
        </div>
      </div>

      {/* Filter Bar */}
      <div className="flex flex-wrap items-center gap-3 rounded-lg border border-border bg-surface/50 p-3">
        <div className="flex items-center gap-2">
          <label
            htmlFor="filter-status"
            className="font-mono text-[11px] uppercase tracking-wider text-muted"
          >
            Status:
          </label>
          <select
            id="filter-status"
            value={statusFilter}
            onChange={(e) =>
              setStatusFilter(e.target.value as ExecutionStatus | "all")
            }
            className="h-8 rounded border border-border bg-background px-2 font-mono text-xs text-foreground focus:border-zinc-500 focus:outline-none"
          >
            <option value="all">All statuses</option>
            <option value="pending">Pending</option>
            <option value="waiting_for_approval">Waiting for approval</option>
            <option value="queued">Queued</option>
            <option value="running">Running</option>
            <option value="reviewing">Reviewing</option>
            <option value="paused">Paused</option>
            <option value="completed">Completed</option>
            <option value="failed">Failed</option>
            <option value="cancelled">Cancelled</option>
            <option value="interrupted">Interrupted</option>
          </select>
        </div>

        <div className="flex items-center gap-2">
          <label
            htmlFor="filter-mode"
            className="font-mono text-[11px] uppercase tracking-wider text-muted"
          >
            Mode:
          </label>
          <select
            id="filter-mode"
            value={modeFilter}
            onChange={(e) =>
              setModeFilter(e.target.value as ExecutionMode | "all")
            }
            className="h-8 rounded border border-border bg-background px-2 font-mono text-xs text-foreground focus:border-zinc-500 focus:outline-none"
          >
            <option value="all">All modes</option>
            <option value="single">Single</option>
            <option value="parallel">Parallel</option>
            <option value="pipeline">Pipeline</option>
            <option value="cross_review">Cross-Review</option>
            <option value="consensus">Consensus</option>
            <option value="collaborative">Collaborative</option>
          </select>
        </div>

        <div className="ml-auto font-mono text-xs text-muted">
          Showing {executions.length} of {total} records
        </div>
      </div>

      {error ? (
        <Card className="border-zinc-700 bg-zinc-900/60">
          <p className="font-mono text-xs text-zinc-300">{error}</p>
        </Card>
      ) : null}

      {executions.length === 0 && !loading ? (
        <EmptyState
          title="No Executions Found"
          description="Submit a task from the Workspace to start your first orchestrated execution."
        />
      ) : (
        <div className="overflow-hidden rounded-lg border border-border bg-surface">
          <table className="w-full text-left font-mono text-xs">
            <thead className="border-b border-border bg-surface/80 text-[11px] uppercase tracking-wider text-muted">
              <tr>
                <th className="px-4 py-3">Execution ID</th>
                <th className="px-4 py-3">Task Title</th>
                <th className="px-4 py-3">Mode</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Steps</th>
                <th className="px-4 py-3">Started</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {executions.map((exec) => (
                <tr
                  key={exec.id}
                  className="transition-colors hover:bg-background/40"
                >
                  <td className="px-4 py-3 font-semibold text-foreground">
                    <Link
                      href={`/executions/${exec.id}`}
                      className="hover:underline"
                    >
                      {truncateId(exec.id, 10)}
                    </Link>
                  </td>
                  <td className="max-w-[220px] truncate px-4 py-3 font-sans text-xs text-foreground">
                    {exec.task_title ?? "—"}
                  </td>
                  <td className="px-4 py-3">
                    <Badge variant="outline">{exec.mode}</Badge>
                  </td>
                  <td className="px-4 py-3">
                    <Badge
                      variant={
                        exec.status === "completed"
                          ? "solid"
                          : exec.status === "failed" || exec.status === "cancelled" || exec.status === "interrupted"
                          ? "muted"
                          : "outline"
                      }
                    >
                      {exec.status}
                    </Badge>
                  </td>
                  <td className="px-4 py-3 text-subtle">
                    {exec.steps.length} step(s)
                  </td>
                  <td className="px-4 py-3 text-muted">
                    {formatTimestamp(exec.started_at)}
                  </td>
                  <td className="px-4 py-3 text-right">
                    <Link href={`/executions/${exec.id}`}>
                      <Button variant="ghost" size="sm">
                        Inspect →
                      </Button>
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </AppShell>
  );
}
