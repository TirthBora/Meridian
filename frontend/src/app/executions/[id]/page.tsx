"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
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
import { ExecutionMessages } from "@/components/workspace/ExecutionMessages";
import { FollowUpForm } from "@/components/workspace/FollowUpForm";
import { ApiError, meridianApi } from "@/lib/api";
import {
  formatCostUsd,
  formatDurationMs,
  formatTimestamp,
  formatTokens,
  truncateId,
} from "@/lib/formatters";
import type { AgentId, ExecutionDetail, StreamEvent } from "@/lib/types";
import { TERMINAL_STATUSES } from "@/lib/types";

const COST_BASIS_LABEL: Record<string, string> = {
  subscription: "subscription (not billed per run)",
  estimated: "API estimate",
  unreliable: "CLI figure unreliable",
  unavailable: "not reported",
};

export default function ExecutionDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const executionId = params.id;

  const [detail, setDetail] = useState<ExecutionDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionLoading, setActionLoading] = useState<string | null>(null);
  const [actionFeedback, setActionFeedback] = useState<string | null>(null);
  const [messagesKey, setMessagesKey] = useState(0);
  const refreshTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Status / step / message frames from the live stream refresh the detail
  // (debounced) so the page follows the run without polling.
  const onStreamEvent = useCallback((event: StreamEvent) => {
    if (event.type === "message") setMessagesKey((k) => k + 1);
    if (event.type === "execution_status" || event.type === "step_update" || event.type === "message") {
      if (refreshTimer.current) clearTimeout(refreshTimer.current);
      refreshTimer.current = setTimeout(() => {
        meridianApi.getExecution(executionId).then(setDetail).catch(() => undefined);
      }, 300);
    }
  }, [executionId]);

  const {
    logs,
    connectionState,
    transport,
    streamError,
    clearLogs,
  } = useExecutionStream({
    executionId,
    enabled: true,
    onEvent: onStreamEvent,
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
    action: "start" | "pause" | "resume" | "cancel" | "retry" | "approve" | "reject"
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
      } else if (action === "approve") {
        updated = await meridianApi.approveExecution(executionId);
      } else if (action === "reject") {
        updated = await meridianApi.rejectExecution(executionId);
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
      if (action === "approve" || action === "reject") {
        setMessagesKey((k) => k + 1);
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
  const isTerminal = !!status && TERMINAL_STATUSES.includes(status);
  const waitingApproval = status === "waiting_for_approval";
  const canStart = status === "pending";
  const canPause = status === "running" || status === "reviewing" || status === "queued";
  const canResume = status === "paused";
  const canCancel = !!status && !isTerminal && !waitingApproval;
  const canRetry = status === "failed" || status === "cancelled" || status === "interrupted";
  const followUpAgents: AgentId[] = Array.from(
    new Set((detail?.steps ?? []).filter((s) => s.status === "completed").map((s) => s.agent_id))
  );
  const reported = detail?.usage_summary?.reported_cost_usd ?? 0;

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
          {waitingApproval && (
            <>
              <Button
                variant="primary"
                size="sm"
                disabled={!!actionLoading}
                onClick={() => handleAction("approve")}
              >
                {actionLoading === "approve" ? "Approving..." : "Approve & Start"}
              </Button>
              <Button
                variant="danger"
                size="sm"
                disabled={!!actionLoading}
                onClick={() => handleAction("reject")}
              >
                {actionLoading === "reject" ? "Rejecting..." : "Reject"}
              </Button>
            </>
          )}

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

      {detail && (detail.approval_reasons ?? []).length > 0 ? (
        <div
          className="rounded border border-zinc-600 bg-zinc-900/70 px-3 py-2 font-mono text-xs text-zinc-200"
          data-testid="approval-gate"
        >
          <Badge variant={detail.approved ? "solid" : "outline"}>
            {detail.approved ? "Approved" : waitingApproval ? "Approval required" : "Sensitive task"}
          </Badge>{" "}
          {(detail.approval_reasons ?? []).join("; ")}. Permissions: {detail.permission_profile}. Pushes, resets
          and deletions stay blocked even when approved.
        </div>
      ) : detail ? (
        <div className="font-mono text-[11px] text-subtle">Permissions: {detail.permission_profile ?? "read_only"}</div>
      ) : null}

      {detail?.parent_execution_id ? (
        <div className="font-mono text-[11px] text-subtle">
          Follow-up of{" "}
          <Link className="underline" href={`/executions/${detail.parent_execution_id}`}>
            {truncateId(detail.parent_execution_id, 8)}
          </Link>
        </div>
      ) : null}

      {detail?.lifecycle_note ? (
        <div className="flex items-start gap-2 rounded border border-zinc-600/60 bg-zinc-950/20 px-3 py-2 font-mono text-xs text-zinc-200">
          <Badge variant="outline">Lifecycle Notice</Badge>
          <span>{detail.lifecycle_note}</span>
          {detail.active_step_ids && detail.active_step_ids.length > 0 ? (
            <span className="text-zinc-400">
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
              <StatusDot status={detail.status} />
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
              API Spend (billed per run)
            </span>
            <p className="mt-2 font-mono text-lg font-semibold text-foreground">
              {formatCostUsd(detail.usage_summary?.estimated_cost_usd)}
            </p>
            {(detail.usage_summary?.cost_bases ?? []).some((b) => b !== "estimated") ? (
              <p className="mt-1 font-mono text-[11px] text-subtle" data-testid="cost-partial">
                Partial: {(detail.usage_summary?.cost_bases ?? [])
                  .filter((b) => b !== "estimated")
                  .map((b) => COST_BASIS_LABEL[b] ?? b)
                  .join(", ")}
              </p>
            ) : null}
            {reported > 0 ? (
              <p className="mt-1 font-mono text-[11px] text-subtle">
                CLI-reported figure (not spend): {formatCostUsd(reported)}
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
                    {step.step_type ? <Badge variant="muted">{step.step_type}</Badge> : null}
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
                  <div>
                    Cost: {step.cost_basis ? COST_BASIS_LABEL[step.cost_basis] ?? step.cost_basis : "-"}
                    {step.cost_basis === "estimated" ? ` ${formatCostUsd(step.estimated_cost_usd)}` : ""}
                  </div>
                  <div>Duration: {formatDurationMs(step.duration_ms)}</div>
                  <div>PID: {step.pid ?? "-"}</div>
                  <div>Model: {step.model ?? "not reported"}</div>
                  <div title={step.session_id ?? undefined}>
                    CLI session: {step.session_id ? truncateId(step.session_id, 8) : "-"}
                  </div>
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

      {detail ? (
        <ExecutionMessages executionId={detail.id} taskId={detail.task_id} refreshKey={messagesKey} />
      ) : null}

      {detail && isTerminal ? <FollowUpForm executionId={detail.id} agents={followUpAgents} /> : null}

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
                        <Badge variant={f.severity === "critical" || f.severity === "high" ? "danger" : "outline"} className="mr-2">
                          {f.severity}
                        </Badge>
                        {f.resolution && f.resolution !== "open" ? (
                          <Badge variant="muted" className="mr-2">{f.resolution}</Badge>
                        ) : null}
                        {f.file ? `${f.file}:${f.line ?? 1} — ` : ""}
                        {f.message}
                        {f.impact ? <div className="mt-1 text-[11px]">Impact: {f.impact}</div> : null}
                        {f.recommendation ? <div className="text-[11px]">Recommendation: {f.recommendation}</div> : null}
                        {f.resolution_note ? <div className="text-[11px]">Note: {f.resolution_note}</div> : null}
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
