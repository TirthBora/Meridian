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
          Expenditure estimates represent pricing models available through
          Claude Pro and Gemini API routing. Where CLIs provide usage metrics,
          they are aggregated; unpriced or local tokens are accounted at $0.00.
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
            {analytics?.completed_executions ?? 0} completed /{" "}
            {analytics?.failed_executions ?? 0} failed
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
            Estimated Cost
          </span>
          <p className="mt-2 font-mono text-2xl font-semibold text-foreground">
            {loading ? "—" : formatCostUsd(analytics?.total_estimated_cost_usd)}
          </p>
          <p className="mt-1 font-mono text-[11px] text-subtle">
            USD model-price accounting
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
                  <th className="px-4 py-3">Estimated Cost</th>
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
                    </td>
                    <td className="px-4 py-3 text-foreground">
                      {agent.executions}
                    </td>
                    <td className="px-4 py-3 text-muted">
                      {formatTokens(agent.input_tokens)}
                    </td>
                    <td className="px-4 py-3 text-muted">
                      {formatTokens(agent.output_tokens)}
                    </td>
                    <td className="px-4 py-3 text-foreground">
                      {formatCostUsd(agent.estimated_cost_usd)}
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
