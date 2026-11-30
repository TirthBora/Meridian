"use client";

import React, { useEffect, useState } from "react";
import { AppShell } from "@/components/layout/AppShell";
import { Card, CardHeader, CardTitle } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { GitSafetyPanel } from "@/components/workspace/GitSafetyPanel";
import { StatusDot } from "@/components/ui/StatusDot";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { ApiError, meridianApi } from "@/lib/api";
import { formatTimestamp } from "@/lib/formatters";
import type { AgentId, AgentSummary } from "@/lib/types";

export default function AgentsPage() {
  const [agents, setAgents] = useState<AgentSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [probingAgent, setProbingAgent] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);
  // A deep probe runs a real (paid) prompt on the agent: require a second click.
  const [confirmDeep, setConfirmDeep] = useState<AgentId | null>(null);

  const loadAgents = async () => {
    try {
      setLoading(true);
      setError(null);
      const res = await meridianApi.listAgents();
      setAgents(res.agents);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Failed to load agent fleet."
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAgents();
  }, []);

  const handleProbe = async (agentId: AgentId, deep = false) => {
    try {
      setProbingAgent(`${agentId}-${deep ? "deep" : "quick"}`);
      setActionNotice(null);
      const updated = await meridianApi.probeAgent(agentId, { deep });
      setAgents((prev) =>
        prev.map((a) => (a.id === agentId ? { ...a, ...updated } : a))
      );
      setActionNotice(
        `Probe completed for ${agentId}: ${updated.health} (${
          updated.cli_version ?? "unknown version"
        })`
      );
    } catch (err) {
      setActionNotice(
        `Probe failed for ${agentId}: ${
          err instanceof ApiError ? err.message : "Unknown error"
        }`
      );
    } finally {
      setProbingAgent(null);
    }
  };

  return (
    <AppShell title="Agent Fleet">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold tracking-tight text-foreground">
            Multi-Agent Fleet Management
          </h2>
          <p className="text-xs text-muted">
            Independent execution environments for Claude Pro, Gemini-backed Claude, and Antigravity Pro.
          </p>
        </div>
        <Button variant="secondary" onClick={loadAgents} disabled={loading}>
          {loading ? "Refreshing..." : "Refresh Status"}
        </Button>
      </div>

      {actionNotice ? (
        <div className="rounded border border-zinc-700 bg-zinc-900/80 px-3 py-2 font-mono text-xs text-zinc-200">
          {actionNotice}
        </div>
      ) : null}

      {error ? (
        <Card className="border-zinc-700 bg-zinc-900/60">
          <p className="font-mono text-xs text-zinc-300">{error}</p>
        </Card>
      ) : null}

      {agents.length === 0 && !loading ? (
        <EmptyState
          title="No Agents Registered"
          description="Ensure the Meridian backend is active at localhost:8000."
        />
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          {agents.map((agent) => {
            const isQuickProbing = probingAgent === `${agent.id}-quick`;
            const isDeepProbing = probingAgent === `${agent.id}-deep`;

            return (
              <Card key={agent.id} className="flex flex-col justify-between">
                <div>
                  <div className="flex items-start justify-between gap-2 border-b border-border pb-3">
                    <div>
                      <div className="flex items-center gap-2">
                        <StatusDot status={agent.health} />
                        <span className="font-semibold text-foreground">
                          {agent.name}
                        </span>
                      </div>
                      <p className="mt-0.5 text-xs text-muted">{agent.role}</p>
                    </div>
                    <Badge variant={agent.available ? "solid" : "muted"}>
                      {agent.paused ? `paused: ${agent.paused_reason}` : agent.health}
                    </Badge>
                  </div>
                  {agent.paused ? (
                    <p className="mt-2 rounded border border-zinc-700/50 bg-zinc-950/20 px-2 py-1 font-mono text-[11px] text-zinc-200">
                      Not dispatched to and not deep-probed. Configuration and worktree are preserved;
                      reactivate by restarting the backend with MERIDIAN_PAUSED_AGENTS=[].
                    </p>
                  ) : null}

                  <div className="mt-4 space-y-3 font-mono text-[11px]">
                    <div>
                      <span className="text-subtle">CLI Executable: </span>
                      <span className="text-foreground">{agent.cli_command}</span>
                    </div>

                    <div>
                      <span className="text-subtle">Version: </span>
                      <span className="text-foreground">
                        {agent.cli_version ?? "Not detected"}
                      </span>
                    </div>

                    {agent.provider ? (
                      <div>
                        <span className="text-subtle">Provider: </span>
                        <span className="text-foreground">{agent.provider}</span>
                      </div>
                    ) : null}

                    <div>
                      <span className="text-subtle">Model: </span>
                      <span className="text-foreground">
                        {agent.model ?? "Default profile"}
                      </span>{" "}
                      {agent.model_verified ? (
                        <Badge variant="outline">Verified</Badge>
                      ) : (
                        <span className="text-subtle">(Unverified)</span>
                      )}
                    </div>

                    {agent.auth_profile ? (
                      <div>
                        <span className="text-subtle">Auth Profile: </span>
                        <span className="text-foreground">{agent.auth_profile}</span>
                      </div>
                    ) : null}

                    <div>
                      <span className="text-subtle">Git Branch: </span>
                      <span className="text-foreground">{agent.branch}</span>
                    </div>

                    <div>
                      <span className="text-subtle">Worktree Path: </span>
                      <p className="break-all text-subtle">{agent.worktree_path}</p>
                    </div>

                    <div>
                      <span className="text-subtle">Last Probed: </span>
                      <span className="text-muted">
                        {formatTimestamp(agent.last_probed_at)}
                      </span>
                    </div>

                    <div className="pt-2">
                      <span className="text-subtle">Capabilities:</span>
                      <div className="mt-1.5 flex flex-wrap gap-1">
                        {agent.capabilities.map((cap) => (
                          <Badge key={cap} variant="outline">
                            {cap}
                          </Badge>
                        ))}
                      </div>
                    </div>
                  </div>
                </div>

                <div className="mt-6 flex items-center gap-2 border-t border-border pt-4">
                  <Button
                    variant="secondary"
                    className="flex-1"
                    disabled={isQuickProbing || isDeepProbing}
                    onClick={() => handleProbe(agent.id, false)}
                  >
                    {isQuickProbing ? "Probing..." : "Quick Probe"}
                  </Button>
                  <Button
                    variant="secondary"
                    className="flex-1"
                    disabled={isQuickProbing || isDeepProbing || !!agent.paused}
                    title={
                      agent.paused
                        ? "Disabled while the agent is paused"
                        : "Runs a short real prompt on this agent; consumes tokens"
                    }
                    onClick={() => {
                      if (confirmDeep !== agent.id) {
                        setConfirmDeep(agent.id);
                        return;
                      }
                      setConfirmDeep(null);
                      handleProbe(agent.id, true);
                    }}
                  >
                    {isDeepProbing
                      ? "Running..."
                      : confirmDeep === agent.id
                        ? "Confirm: uses tokens"
                        : "Deep Probe"}
                  </Button>
                </div>
              </Card>
            );
          })}
        </div>
      )}
      <GitSafetyPanel />
    </AppShell>
  );
}
