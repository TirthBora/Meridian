"use client";

import React, { useEffect, useState } from "react";
import { AppShell } from "@/components/layout/AppShell";
import { Card, CardHeader, CardTitle } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { ApiError, meridianApi } from "@/lib/api";
import {
  formatCostUsd,
  formatDurationMs,
  formatTokens,
} from "@/lib/formatters";
import type { AnalyticsSummary } from "@/lib/types";

export default function AnalyticsPage() {
  const [analytics, setAnalytics] = useState<AnalyticsSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAnalytics = async () => {
    try {
      setLoading(true);
      setError(null);
      const res = await meridianApi.getAnalyticsSummary();
      setAnalytics(res);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Failed to load telemetry analytics."
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAnalytics();
  }, []);

  const totalTokens =
    (analytics?.total_input_tokens ?? 0) +
    (analytics?.total_output_tokens ?? 0);

  return (
    <AppShell title="Telemetry & Usage Analytics">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold tracking-tight text-foreground">
            Usage Accounting & Telemetry
          </h2>
          <p className="text-xs text-muted">
            Token consumption, latency profiling, and estimated API expenditure.
          </p>
        </div>
        <Button variant="secondary" onClick={loadAnalytics} disabled={loading}>
          {loading ? "Refreshing..." : "Refresh"}
        </Button>
      </div>

      {error ? (
        <Card className="border-zinc-700 bg-zinc-900/60">
          <p className="font-mono text-xs text-zinc-300">{error}</p>
        </Card>
      ) : null}

      {/* Partial Cost Notice per API_COMPAT.md */}
      <div className="flex items-start gap-2.5 rounded-lg border border-border bg-surface/50 p-3 font-mono text-xs text-muted">
        <Badge variant="outline">Notice</Badge>
        <p>
          Tokens are what each CLI reported. &quot;API spend&quot; counts only API-billed runs. Claude Pro is a
          subscription (its CLI&apos;s API-list-price figure is shown as &quot;reported&quot;, not spend); Gemini via
          LiteLLM is billed by Google Cloud and Claude Code&apos;s figure for it is unreliable; Antigravity quota is not
          reported. Meridian never invents a cost.
        </p>
      </div>

      {/* Metric Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <span className="font-mono text-[11px] uppercase tracking-wider text-muted">
            Total Executions
          </span>
          <p className="mt-2 font-mono text-2xl font-semibold text-foreground">
            {loading ? "—" : analytics?.total_executions ?? 0}
          </p>
          <p className="mt-1 font-mono text-[11px] text-subtle">
            {analytics?.completed_executions ?? 0} completed / {analytics?.failed_executions ?? 0} failed /{" "}
            {analytics?.cancelled_executions ?? 0} cancelled
          </p>
          <p className="mt-1 font-mono text-[11px] text-subtle">
            {analytics?.interrupted_executions ?? 0} interrupted · {analytics?.retried_executions ?? 0} retries ·{" "}
            {analytics?.active_executions ?? 0} active · {analytics?.usage_errors ?? 0} provider errors
          </p>
        </Card>

        <Card>
          <span className="font-mono text-[11px] uppercase tracking-wider text-muted">
            Total Tokens
          </span>
          <p className="mt-2 font-mono text-2xl font-semibold text-foreground">
            {loading ? "—" : formatTokens(totalTokens)}
          </p>
          <p className="mt-1 font-mono text-[11px] text-subtle">
            in {formatTokens(analytics?.total_input_tokens)} / out{" "}
            {formatTokens(analytics?.total_output_tokens)}
          </p>
        </Card>

        <Card>
          <span className="font-mono text-[11px] uppercase tracking-wider text-muted">
            API Spend
          </span>
          <p className="mt-2 font-mono text-2xl font-semibold text-foreground">
            {loading ? "—" : formatCostUsd(analytics?.total_estimated_cost_usd)}
          </p>
          <p className="mt-1 font-mono text-[11px] text-subtle">
            {analytics?.cost_is_partial ? "Partial: subscription / unreliable / unreported excluded" : "API-billed runs only"}
          </p>
        </Card>

        <Card>
          <span className="font-mono text-[11px] uppercase tracking-wider text-muted">
            Mean Latency
          </span>
          <p className="mt-2 font-mono text-2xl font-semibold text-foreground">
            {loading ? "—" : formatDurationMs(analytics?.avg_duration_ms)}
          </p>
          <p className="mt-1 font-mono text-[11px] text-subtle">
            Average execution duration
          </p>
        </Card>
      </div>

      {/* Per-Agent Breakdown */}
      <Card>
        <CardHeader>
          <CardTitle>Agent Fleet Performance Breakdown</CardTitle>
        </CardHeader>

        {!analytics?.by_agent || analytics.by_agent.length === 0 ? (
          <EmptyState
            title="No Agent Records"
            description="Agent performance metrics will display after executions are run."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left font-mono text-xs">
              <thead className="border-b border-border text-[11px] uppercase tracking-wider text-muted">
                <tr>
                  <th className="px-4 py-3">Agent</th>
                  <th className="px-4 py-3">Executions</th>
                  <th className="px-4 py-3">Input Tokens</th>
                  <th className="px-4 py-3">Output Tokens</th>
                  <th className="px-4 py-3">Steps ok / failed</th>
                  <th className="px-4 py-3">Provider · Model</th>
                  <th className="px-4 py-3">Cost basis</th>
                  <th className="px-4 py-3">Mean Latency</th>
                  <th className="px-4 py-3 text-right">Success Rate</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {analytics.by_agent.map((agent) => (
                  <tr
                    key={agent.agent_id}
                    className="hover:bg-background/40"
                  >
                    <td className="px-4 py-3 font-semibold text-foreground">
                      <Badge variant="outline">{agent.agent_id}</Badge>
                      {agent.paused ? <span className="ml-2 text-[10px] text-zinc-400 uppercase">paused</span> : null}
                    </td>
                    <td className="px-4 py-3 text-foreground">
                      {agent.executions}
                      <div className="text-[10px] text-muted">{agent.requests ?? 0} CLI runs</div>
                    </td>
                    <td className="px-4 py-3 text-muted">
                      {formatTokens(agent.input_tokens)}
                      {agent.cache_read_tokens || agent.cache_write_tokens ? (
                        <div className="text-[10px]">
                          cache r {formatTokens(agent.cache_read_tokens ?? 0)} / w {formatTokens(agent.cache_write_tokens ?? 0)}
                        </div>
                      ) : null}
                    </td>
                    <td className="px-4 py-3 text-muted">
                      {formatTokens(agent.output_tokens)}
                    </td>
                    <td className="px-4 py-3 text-muted">
                      {agent.completed_steps ?? 0} / {agent.failed_steps ?? 0}
                      {agent.retried_executions ? ` · ${agent.retried_executions} retried` : ""}
                      {agent.usage_unreported_steps ? ` · ${agent.usage_unreported_steps} w/o usage` : ""}
                    </td>
                    <td className="px-4 py-3 text-muted">
                      {(agent.providers ?? []).join(", ") || "-"} · {(agent.models ?? []).join(", ") || "not reported"}
                    </td>
                    <td className="px-4 py-3 text-foreground" title={agent.billing_note}>
                      {(agent.cost_bases ?? []).join(", ") || "-"}
                      {agent.estimated_cost_usd ? ` · ${formatCostUsd(agent.estimated_cost_usd)}` : ""}
                      {agent.reported_cost_usd ? (
                        <span className="block text-[10px] text-subtle">
                          reported (not spend): {formatCostUsd(agent.reported_cost_usd)}
                        </span>
                      ) : null}
                    </td>
                    <td className="px-4 py-3 text-muted">
                      {formatDurationMs(agent.avg_duration_ms)}
                    </td>
                    <td className="px-4 py-3 text-right font-semibold text-foreground">
                      {(agent.success_rate * 100).toFixed(1)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </AppShell>
  );
}
