"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/layout/AppShell";
import { Card, CardHeader, CardTitle } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { ApiError, meridianApi } from "@/lib/api";
import { formatTimestamp } from "@/lib/formatters";
import type { DiagnosticsHealth } from "@/lib/types";

/** Unified service health. No check invokes an agent, so no tokens or quota are spent. */
export default function HealthPage() {
  const [data, setData] = useState<DiagnosticsHealth | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setError(null);
      setData(await meridianApi.getDiagnosticsHealth());
    } catch (err) {
      setError(err instanceof ApiError ? `Backend unreachable or failing: ${err.message}` : "Backend unreachable.");
      setData(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <AppShell title="Health">
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-lg font-semibold tracking-tight text-foreground">Service Health</h2>
            <p className="text-xs text-muted">
              Backend, database, CLIs, proxy, process manager, WebSocket, worktrees and approvals. Paused agents are
              reported, never invoked.
            </p>
          </div>
          <Button type="button" variant="secondary" loading={loading} onClick={load}>Re-check</Button>
        </div>
        {error ? (
          <p role="alert" className="rounded border border-zinc-500 bg-zinc-900 px-3 py-2 font-mono text-xs">
            {error}. Start it with <code>scripts/meridian.ps1 start</code>.
          </p>
        ) : null}
        {data ? (
          <Card>
            <CardHeader>
              <CardTitle>Overall: {data.status}</CardTitle>
              <span className="font-mono text-[11px] text-muted">checked {formatTimestamp(data.checked_at)}</span>
            </CardHeader>
            <ul className="divide-y divide-border">
              {data.components.map((c) => (
                <li key={c.name} className="flex flex-col gap-1 py-2 sm:flex-row sm:items-start sm:gap-4">
                  <span className="w-40 shrink-0 font-mono text-xs text-foreground">{c.name}</span>
                  <Badge variant={c.status === "healthy" ? "solid" : c.status === "paused" ? "muted" : "danger"}>
                    {c.status}
                  </Badge>
                  <div className="flex-1 font-mono text-xs">
                    <div className="text-zinc-300">{c.detail}</div>
                    {c.remediation ? <div className="text-muted">Fix: {c.remediation}</div> : null}
                  </div>
                </li>
              ))}
            </ul>
          </Card>
        ) : null}
      </div>
    </AppShell>
  );
}
