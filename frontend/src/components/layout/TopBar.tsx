"use client";

import React, { useEffect, useState } from "react";
import { meridianApi } from "@/lib/api";
import type { AgentSummary, HealthResponse } from "@/lib/types";
import { StatusDot } from "@/components/ui/StatusDot";

export interface TopBarProps {
  title?: string;
}

export function TopBar({ title }: TopBarProps) {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [backendOnline, setBackendOnline] = useState<boolean | null>(null);
  const [agents, setAgents] = useState<AgentSummary[]>([]);

  useEffect(() => {
    let mounted = true;

    const loadStatus = async () => {
      try {
        const [healthRes, agentsRes] = await Promise.all([
          meridianApi.health(),
          meridianApi.listAgents(),
        ]);
        if (!mounted) return;
        setHealth(healthRes);
        setBackendOnline(healthRes.status === "ok");
        setAgents(agentsRes.agents);
      } catch {
        if (!mounted) return;
        setBackendOnline(false);
      }
    };

    loadStatus();
    const interval = setInterval(loadStatus, 15000);
    return () => {
      mounted = false;
      clearInterval(interval);
    };
  }, []);

  return (
    <header className="flex h-14 shrink-0 items-center justify-between border-b border-border bg-background px-6">
      <div className="flex items-center gap-3">
        {title ? (
          <h1 className="font-mono text-xs font-semibold uppercase tracking-wider text-foreground">
            {title}
          </h1>
        ) : null}
      </div>

      <div className="flex items-center gap-5">
        <div className="hidden items-center gap-3 md:flex">
          {agents.map((agent) => (
            <StatusDot
              key={agent.id}
              status={agent.health}
              label={`${agent.id}:${agent.health}`}
            />
          ))}
        </div>

        <div className="h-4 w-px bg-border" />

        <div className="flex items-center gap-2 font-mono text-xs">
          <StatusDot
            status={
              backendOnline === null
                ? "pending"
                : backendOnline
                ? "ready"
                : "unavailable"
            }
          />
          <span className="text-muted">
            {backendOnline === null
              ? "checking backend..."
              : backendOnline
              ? `api:${health?.version ?? "ok"}`
              : "api:offline"}
          </span>
        </div>
      </div>
    </header>
  );
}
