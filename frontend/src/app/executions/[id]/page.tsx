"use client";

import React, { useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { AppShell } from "@/components/layout/AppShell";
import { Card, CardHeader, CardTitle } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { StatusDot } from "@/components/ui/StatusDot";
import { Button } from "@/components/ui/Button";
import { LogViewer } from "@/components/ui/LogViewer";
import { EmptyState } from "@/components/ui/EmptyState";
import { useExecutionStream } from "@/hooks/useExecutionStream";
import { ApiError, meridianApi } from "@/lib/api";
import {
  formatCostUsd,
  formatDurationMs,
  formatTimestamp,
  formatTokens,
  truncateId,
} from "@/lib/formatters";
import type { ExecutionDetail } from "@/lib/types";

export default function ExecutionDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const executionId = params.id;

  const [detail, setDetail] = useState<ExecutionDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionLoading, setActionLoading] = useState<string | null>(null);
  const [actionFeedback, setActionFeedback] = useState<string | null>(null);

  const {
    logs,
    connectionState,
    transport,
    streamError,
    clearLogs,
  } = useExecutionStream({
    executionId,
    enabled: true,
  });

  const loadDetail = async () => {
    if (!executionId) return;
    try {
      setLoading(true);
      setError(null);
      const res = await meridianApi.getExecution(executionId);
      setDetail(res);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Failed to load execution detail."
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDetail();
  }, [executionId]);

  const handleAction = async (
    action: "start" | "pause" | "resume" | "cancel" | "retry"
  ) => {
    if (!executionId) return;
    setActionLoading(action);
    setActionFeedback(null);
    try {
      let updated: ExecutionDetail;
      if (action === "start") {
        updated = await meridianApi.startExecution(executionId);
      } else if (action === "pause") {
        updated = await meridianApi.pauseExecution(executionId);
      } else if (action === "resume") {
        updated = await meridianApi.resumeExecution(executionId);
      } else if (action === "cancel") {
        updated = await meridianApi.cancelExecution(executionId);
      } else {
        // Retry returns a brand new execution run per API contract!
        const newRun = await meridianApi.retryExecution(executionId);
        setActionFeedback(
          `Execution retried successfully! Redirecting to new run ${truncateId(
            newRun.id
          )}...`
        );
        router.push(`/executions/${newRun.id}`);
        return;
      }
      setDetail(updated);
      setActionFeedback(`Action '${action}' executed successfully.`);
    } catch (err) {
      if (err instanceof ApiError && err.isConflict()) {
        setActionFeedback(
          `Action unavailable: ${err.message} (state transition conflict)`
        );
      } else {
        setActionFeedback(
          err instanceof ApiError ? err.message : "Operation failed."
        );
      }
    } finally {
      setActionLoading(null);
    }
  };

  const status = detail?.status;
  const canStart = status === "pending";
  const canPause = status === "running";
  const canResume = status === "paused";
  const canCancel =
    status === "pending" || status === "running" || status === "paused";
  const canRetry = status === "failed" || status === "cancelled";

  return (
    <AppShell title={`Execution ${truncateId(executionId, 8)}`}>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <Link
              href="/executions"
              className="font-mono text-xs text-muted hover:text-foreground"
            >
              ← Executions
            </Link>
            <span className="text-subtle">/</span>
            <span className="font-mono text-xs font-semibold text-foreground">
              {truncateId(executionId, 12)}
            </span>
            {detail ? (
              <Badge
                variant={
                  detail.status === "completed"
                    ? "solid"
                    : detail.status === "failed" || detail.status === "cancelled"
                    ? "muted"
                    : "outline"
                }
              >
                {detail.status}
              </Badge>
            ) : null}
            {detail ? <Badge variant="outline">{detail.mode}</Badge> : null}
          </div>
          <h2 className="text-lg font-semibold tracking-tight text-foreground">
            {detail?.task_title ?? "Execution Run"}
          </h2>
        </div>

        {/* Action Controls */}
        <div className="flex flex-wrap items-center gap-2">
          {canStart && (
            <Button
              variant="primary"
              size="sm"
              disabled={!!actionLoading}
              onClick={() => handleAction("start")}
            >
              {actionLoading === "start" ? "Starting..." : "Start Run"}
            </Button>
          )}

          {canPause && (
            <Button
              variant="secondary"
              size="sm"
              disabled={!!actionLoading}
              onClick={() => handleAction("pause")}
            >
              {actionLoading === "pause" ? "Pausing..." : "Pause"}
            </Button>
          )}

          {canResume && (
            <Button
              variant="primary"
              size="sm"
              disabled={!!actionLoading}
              onClick={() => handleAction("resume")}
            >
              {actionLoading === "resume" ? "Resuming..." : "Resume"}
            </Button>
          )}

          {canCancel && (
            <Button
              variant="danger"
              size="sm"
              disabled={!!actionLoading}
              onClick={() => handleAction("cancel")}
            >
              {actionLoading === "cancel" ? "Cancelling..." : "Cancel"}
            </Button>
          )}

          {canRetry && (
            <Button
              variant="secondary"
              size="sm"
              disabled={!!actionLoading}
              onClick={() => handleAction("retry")}
            >
              {actionLoading === "retry" ? "Retrying..." : "Retry Run"}
            </Button>
          )}

          <Button
            variant="ghost"
            size="sm"
            onClick={loadDetail}
            disabled={loading}
          >
            Refresh
          </Button>
        </div>
      </div>

      {actionFeedback ? (
        <div className="rounded border border-zinc-700 bg-zinc-900/80 px-3 py-2 font-mono text-xs text-zinc-200">
          {actionFeedback}
        </div>
      ) : null}

      {detail?.lifecycle_note ? (
        <div className="flex items-start gap-2 rounded border border-amber-600/60 bg-amber-950/20 px-3 py-2 font-mono text-xs text-amber-200">
          <Badge variant="outline">Lifecycle Notice</Badge>
          <span>{detail.lifecycle_note}</span>
          {detail.active_step_ids && detail.active_step_ids.length > 0 ? (
            <span className="text-amber-400">
              ({detail.active_step_ids.length} step(s) running in background)
            </span>
          ) : null}
        </div>
      ) : null}

      {error ? (
        <Card className="border-zinc-700 bg-zinc-900/60">
          <p className="font-mono text-xs text-zinc-300">{error}</p>
        </Card>
      ) : null}

      {/* Telemetry Metrics */}
      {detail ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Card>
            <span className="font-mono text-[11px] uppercase tracking-wider text-muted">
              Status & Mode
            </span>
            <div className="mt-2 flex items-center gap-2">
              <StatusDot
                status={
                  detail.status === "completed"
                    ? "ready"
                    : detail.status === "failed" || detail.status === "cancelled"
                    ? "unavailable"
                    : "busy"
                }
              />
              <span className="font-mono text-sm font-semibold capitalize text-foreground">
                {detail.status}
              </span>
            </div>
            <p className="mt-1 font-mono text-[11px] text-subtle">
              Mode: {detail.mode}
            </p>
          </Card>

          <Card>
            <span className="font-mono text-[11px] uppercase tracking-wider text-muted">
              Timeline
            </span>
            <p className="mt-2 font-mono text-xs text-foreground">
              Started: {formatTimestamp(detail.started_at)}
            </p>
            <p className="mt-1 font-mono text-[11px] text-subtle">
              Completed: {formatTimestamp(detail.completed_at)}
            </p>
          </Card>

          <Card>
            <span className="font-mono text-[11px] uppercase tracking-wider text-muted">
              Token Consumption
            </span>
            <p className="mt-2 font-mono text-lg font-semibold text-foreground">
              {formatTokens(
                (detail.usage_summary?.input_tokens ?? 0) +
                  (detail.usage_summary?.output_tokens ?? 0)
              )}
            </p>
            <p className="mt-1 font-mono text-[11px] text-subtle">
              in {formatTokens(detail.usage_summary?.input_tokens)} / out{" "}
              {formatTokens(detail.usage_summary?.output_tokens)}
            </p>
          </Card>

          <Card>
            <span className="font-mono text-[11px] uppercase tracking-wider text-muted">
              Estimated Cost
            </span>
            <p className="mt-2 font-mono text-lg font-semibold text-foreground">
              {formatCostUsd(detail.usage_summary?.estimated_cost_usd)}
            </p>
            {(detail.usage_summary?.cost_bases ?? []).some((b) => b !== "estimated") ? (
              <p className="mt-1 font-mono text-[11px] text-subtle" data-testid="cost-partial">
                Partial: excludes agents whose cost is unreliable or not reported
              </p>
            ) : null}
            <p className="mt-1 font-mono text-[11px] text-subtle">
              Duration: {formatDurationMs(detail.usage_summary?.duration_ms)}
            </p>
          </Card>
        </div>
      ) : null}

      {/* Step Timeline */}
      <section className="space-y-3">
        <h3 className="font-mono text-xs font-semibold uppercase tracking-wider text-muted">
          Execution Steps
        </h3>
        {detail?.steps && detail.steps.length > 0 ? (
          <div className="space-y-2">
            {detail.steps.map((step, idx) => (
              <Card key={step.id ?? idx} className="p-3">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2">
                  <div className="flex items-center gap-2 font-mono text-xs">
                    <span className="font-semibold text-muted">
                      #{step.step_order ?? step.step_index ?? idx + 1}
                    </span>
                    <Badge variant="outline">{step.agent_id}</Badge>
                    <span className="font-medium text-foreground">
                      {step.name ?? `Step ${idx + 1}`}
                    </span>
                  </div>
                  <Badge
                    variant={
                      step.status === "completed"
                        ? "solid"
                        : step.status === "failed"
                        ? "muted"
                        : "outline"
                    }
                  >
                    {step.status}
                  </Badge>
                </div>

                <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-3 font-mono text-[11px] text-subtle">
                  <div>
                    Tokens: in {formatTokens(step.input_tokens)} / out{" "}
                    {formatTokens(step.output_tokens)}
                  </div>
                  <div>Cost: {formatCostUsd(step.estimated_cost_usd)}</div>
                  <div>Duration: {formatDurationMs(step.duration_ms)}</div>
                </div>

                {step.output_summary ? (
                  <div className="mt-2 rounded bg-background p-2 font-mono text-xs text-foreground">
                    <span className="text-subtle">Summary: </span>
                    {step.output_summary}
                  </div>
                ) : null}

                {step.error_message ? (
                  <div className="mt-2 rounded border border-zinc-700 bg-zinc-900 p-2 font-mono text-xs text-zinc-300">
                    <span className="text-zinc-400">Error: </span>
                    {step.error_message}
                  </div>
                ) : null}
              </Card>
            ))}
          </div>
        ) : (
          <EmptyState
            title="No Steps Recorded"
            description="Steps will populate as agents execute this task."
          />
        )}
      </section>

      {/* Live Stream & Logs */}
      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <h3 className="font-mono text-xs font-semibold uppercase tracking-wider text-muted">
              Live Stream & Output Logs
            </h3>
            <Badge
              variant={
                transport === "websocket"
                  ? "solid"
                  : transport === "sse"
                  ? "outline"
                  : "muted"
              }
            >
              {transport.toUpperCase()}
            </Badge>
            <Badge variant="outline">{connectionState}</Badge>
          </div>
          <Button variant="ghost" size="sm" onClick={clearLogs}>
            Clear Logs
          </Button>
        </div>

        {streamError ? (
          <div className="rounded border border-zinc-700 bg-zinc-900/60 px-3 py-1.5 font-mono text-[11px] text-zinc-300">
            {streamError}
          </div>
        ) : null}

        <LogViewer logs={logs} />
      </section>

      {/* Associated Cross-Reviews */}
      {detail?.reviews && detail.reviews.length > 0 ? (
        <section className="space-y-3">
          <h3 className="font-mono text-xs font-semibold uppercase tracking-wider text-muted">
            Associated Cross-Reviews
          </h3>
          <div className="space-y-3">
            {detail.reviews.map((rev) => (
              <Card key={rev.id} className="space-y-2">
                <div className="flex items-center justify-between border-b border-border pb-2">
                  <div className="flex items-center gap-2 font-mono text-xs">
                    <Badge variant="outline">{rev.author_agent}</Badge>
                    <span className="text-subtle">reviewed by</span>
                    <Badge variant="solid">{rev.reviewer_agent}</Badge>
                  </div>
                  <Badge variant={rev.decision === "approved" ? "solid" : "muted"}>
                    {rev.decision}
                  </Badge>
                </div>
                <p className="text-xs text-foreground">{rev.summary}</p>
                {rev.findings && rev.findings.length > 0 ? (
                  <div className="mt-2 space-y-1 font-mono text-[11px]">
                    <span className="text-subtle">Findings ({rev.findings.length}):</span>
                    {rev.findings.map((f, i) => (
                      <div
                        key={i}
                        className="rounded border border-border bg-background px-2 py-1 text-muted"
                      >
                        <Badge variant="outline" className="mr-2">
                          {f.severity}
                        </Badge>
                        {f.file ? `${f.file}:${f.line ?? 1} — ` : ""}
                        {f.message}
                      </div>
                    ))}
                  </div>
                ) : null}
              </Card>
            ))}
          </div>
        </section>
      ) : null}
    </AppShell>
  );
}
