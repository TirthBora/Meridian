"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { AppShell } from "@/components/layout/AppShell";
import { CommandCenter } from "@/components/CommandCenter";
import { Card, CardHeader, CardTitle } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { StatusDot } from "@/components/ui/StatusDot";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { meridianApi } from "@/lib/api";
import {
  formatCostUsd,
  formatDurationMs,
  formatRelativeTime,
  formatTokens,
  truncateId,
} from "@/lib/formatters";
import type {
  AgentSummary,
  AnalyticsSummary,
  ExecutionSummary,
  ReviewRecord,
} from "@/lib/types";

export default function OverviewPage() {
  const [agents, setAgents] = useState<AgentSummary[]>([]);
  const [executions, setExecutions] = useState<ExecutionSummary[]>([]);
  const [reviews, setReviews] = useState<ReviewRecord[]>([]);
  const [analytics, setAnalytics] = useState<AnalyticsSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let mounted = true;
    const load = async () => {
      try {
        const [agentsRes, execsRes, reviewsRes, analyticsRes] =
          await Promise.allSettled([
            meridianApi.listAgents(),
            meridianApi.listExecutions({ limit: 5 }),
            meridianApi.listReviews(),
            meridianApi.getAnalyticsSummary(),
          ]);

        if (!mounted) return;

        if (agentsRes.status === "fulfilled") setAgents(agentsRes.value.agents);
        if (execsRes.status === "fulfilled")
          setExecutions(execsRes.value.executions);
        if (reviewsRes.status === "fulfilled")
          setReviews(reviewsRes.value.reviews.slice(0, 5));
        if (analyticsRes.status === "fulfilled")
          setAnalytics(analyticsRes.value);

        if (
          agentsRes.status === "rejected" &&
          execsRes.status === "rejected" &&
          reviewsRes.status === "rejected" &&
          analyticsRes.status === "rejected"
        ) {
          setError("Unable to reach Meridian backend at localhost:8000.");
        } else {
          setError(null);
        }
      } finally {
        if (mounted) setLoading(false);
      }
    };

    load();
    return () => {
      mounted = false;
    };
  }, []);

  const totalTokens =
    (analytics?.total_input_tokens ?? 0) +
    (analytics?.total_output_tokens ?? 0);

  return (
    <AppShell title="Overview">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold tracking-tight text-foreground">
            Meridian Control Plane
          </h2>
          <p className="text-xs text-muted">
            Real-time status across Claude, Gemini, and Antigravity engineering
            agents.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link href="/workspace">
            <Button variant="primary">New Task</Button>
          </Link>
          <Link href="/executions">
            <Button variant="secondary">View Executions</Button>
          </Link>
        </div>
      </div>

      {error ? (
        <Card className="border-zinc-600 bg-zinc-900/60">
          <p className="font-mono text-xs text-zinc-200">{error}</p>
        </Card>
      ) : null}

      {/* Multi-Agent Command Center & 3-Panel CLI Terminals */}
      <CommandCenter />

      {/* Telemetry Summary */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <p className="font-mono text-[11px] uppercase tracking-wider text-muted">
            Total Executions
          </p>
          <p className="mt-2 font-mono text-2xl font-semibold text-foreground">
            {loading ? "—" : analytics?.total_executions ?? 0}
          </p>
          <p className="mt-1 font-mono text-[11px] text-subtle">
            {analytics?.completed_executions ?? 0} completed /{" "}
            {analytics?.failed_executions ?? 0} failed
          </p>
        </Card>

        <Card>
          <p className="font-mono text-[11px] uppercase tracking-wider text-muted">
            Total Tokens
          </p>
          <p className="mt-2 font-mono text-2xl font-semibold text-foreground">
            {loading ? "—" : formatTokens(totalTokens)}
          </p>
          <p className="mt-1 font-mono text-[11px] text-subtle">
            in {formatTokens(analytics?.total_input_tokens)} / out{" "}
            {formatTokens(analytics?.total_output_tokens)}
          </p>
        </Card>

        <Card>
          <p className="font-mono text-[11px] uppercase tracking-wider text-muted">
            Estimated Cost
          </p>
          <p className="mt-2 font-mono text-2xl font-semibold text-foreground">
            {loading ? "—" : formatCostUsd(analytics?.total_estimated_cost_usd)}
          </p>
          <p className="mt-1 font-mono text-[11px] text-subtle">
            Cumulative USD accounting
          </p>
        </Card>

        <Card>
          <p className="font-mono text-[11px] uppercase tracking-wider text-muted">
            Avg Duration
          </p>
          <p className="mt-2 font-mono text-2xl font-semibold text-foreground">
            {loading ? "—" : formatDurationMs(analytics?.avg_duration_ms)}
          </p>
          <p className="mt-1 font-mono text-[11px] text-subtle">
            Mean execution latency
          </p>
        </Card>
      </div>

      {/* Agent Status Cards */}
      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="font-mono text-xs font-semibold uppercase tracking-wider text-muted">
            Agent Fleet
          </h3>
          <Link
            href="/agents"
            className="font-mono text-xs text-muted hover:text-foreground"
          >
            Manage adapters →
          </Link>
        </div>

        {agents.length === 0 && !loading ? (
          <EmptyState
            title="No Agents Registered"
            description="Start the Meridian backend to inspect Claude, Gemini, and Antigravity CLI adapters."
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            {agents.map((agent) => (
              <Card key={agent.id}>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <StatusDot status={agent.health} />
                      <span className="text-sm font-semibold text-foreground">
                        {agent.name}
                      </span>
                    </div>
                    <p className="mt-0.5 text-xs text-muted">{agent.role}</p>
                  </div>
                  <Badge variant={agent.available ? "solid" : "muted"}>
                    {agent.health}
                  </Badge>
                </div>

                <div className="mt-4 space-y-1.5 border-t border-border pt-3 font-mono text-[11px]">
                  <div className="flex justify-between gap-2">
                    <span className="text-subtle">cli</span>
                    <span className="truncate text-zinc-200">
                      {agent.cli_version ?? agent.cli_command}
                    </span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span className="text-subtle">branch</span>
                    <span className="truncate text-zinc-300">
                      {agent.branch}
                    </span>
                  </div>
                </div>
              </Card>
            ))}
          </div>
        )}
      </section>

      {/* Active Executions & Recent Cross-Reviews */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Recent Executions</CardTitle>
            <Link
              href="/executions"
              className="font-mono text-xs text-muted hover:text-foreground"
            >
              All →
            </Link>
          </CardHeader>
          {executions.length === 0 ? (
            <p className="py-6 text-center font-mono text-xs text-subtle">
              No executions recorded yet.
            </p>
          ) : (
            <div className="divide-y divide-border">
              {executions.map((exec) => (
                <Link
                  key={exec.id}
                  href={`/executions/${exec.id}`}
                  className="flex items-center justify-between gap-3 py-2.5 transition-colors hover:bg-zinc-900/50"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <StatusDot status={exec.status} />
                      <span className="truncate font-mono text-xs text-foreground">
                        {exec.task_title ?? truncateId(exec.id)}
                      </span>
                    </div>
                    <div className="mt-0.5 flex items-center gap-2 font-mono text-[11px] text-subtle">
                      <span>{exec.mode}</span>
                      <span>•</span>
                      <span>{formatRelativeTime(exec.started_at)}</span>
                    </div>
                  </div>
                  <Badge variant="outline">{exec.status}</Badge>
                </Link>
              ))}
            </div>
          )}
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Recent Cross-Reviews</CardTitle>
            <Link
              href="/reviews"
              className="font-mono text-xs text-muted hover:text-foreground"
            >
              Queue →
            </Link>
          </CardHeader>
          {reviews.length === 0 ? (
            <p className="py-6 text-center font-mono text-xs text-subtle">
              No cross-reviews submitted yet.
            </p>
          ) : (
            <div className="divide-y divide-border">
              {reviews.map((rev) => (
                <div
                  key={rev.id}
                  className="flex items-start justify-between gap-3 py-2.5"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 font-mono text-xs text-foreground">
                      <span>{rev.author_agent}</span>
                      <span className="text-subtle">→</span>
                      <span>{rev.reviewer_agent}</span>
                    </div>
                    <p className="mt-0.5 truncate text-xs text-muted">
                      {rev.summary}
                    </p>
                  </div>
                  <Badge
                    variant={
                      rev.decision === "approved"
                        ? "solid"
                        : rev.decision === "rejected"
                        ? "danger"
                        : "outline"
                    }
                  >
                    {rev.decision}
                  </Badge>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </AppShell>
  );
}
