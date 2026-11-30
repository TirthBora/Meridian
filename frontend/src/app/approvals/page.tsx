"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { AppShell } from "@/components/layout/AppShell";
import { Card, CardHeader, CardTitle } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { ApiError, meridianApi } from "@/lib/api";
import { formatTimestamp } from "@/lib/formatters";
import type { ApprovalRecord } from "@/lib/types";

/** Approval Center: every pending human decision, with risk, reasons and requester. */
export default function ApprovalsPage() {
  const [items, setItems] = useState<ApprovalRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<{ id: string; decision: "approved" | "rejected" } | null>(null);

  const load = useCallback(async () => {
    try {
      setError(null);
      const res = await meridianApi.listApprovals();
      setItems(res.approvals);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load approvals.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, [load]);

  const decide = async (id: string, decision: "approved" | "rejected") => {
    setBusy(id);
    setError(null);
    try {
      await meridianApi.submitApprovalDecision(id, { decision, note: notes[id] || undefined });
      setConfirming(null);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Decision failed.");
    } finally {
      setBusy(null);
    }
  };

  const pending = items.filter((a) => a.status === "pending");
  const history = items.filter((a) => a.status !== "pending");

  return (
    <AppShell title="Approvals">
      <div className="space-y-6">
        <div>
          <h2 className="text-lg font-semibold tracking-tight text-foreground">Approval Center</h2>
          <p className="text-xs text-muted">
            Sensitive work waits here until you decide. Agents can request but never approve; requests expire.
          </p>
        </div>
        {error ? (
          <p role="alert" className="rounded border border-zinc-500 bg-zinc-900 px-3 py-2 font-mono text-xs text-zinc-100">
            {error}
          </p>
        ) : null}

        <Card>
          <CardHeader>
            <CardTitle>Pending ({pending.length})</CardTitle>
            <Button type="button" variant="ghost" onClick={load}>
              Refresh
            </Button>
          </CardHeader>
          {loading ? (
            <p className="font-mono text-xs text-muted">Loading…</p>
          ) : pending.length === 0 ? (
            <EmptyState title="Nothing waiting" description="No sensitive operation is waiting for your decision." />
          ) : (
            <ul className="space-y-3">
              {pending.map((a) => (
                <li key={a.id} className="rounded border border-border bg-background p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Badge variant={a.risk === "high" ? "danger" : "outline"}>risk {a.risk}</Badge>
                      <Badge variant="muted">{a.operation_type}</Badge>
                      <span className="font-mono text-xs text-muted">requested by {a.requested_by}</span>
                    </div>
                    <span className="font-mono text-[11px] text-muted">
                      expires {formatTimestamp(a.expires_at ?? null)}
                    </span>
                  </div>
                  <p className="mt-2 text-sm text-foreground">{a.description}</p>
                  {a.reasons.length ? (
                    <p className="mt-1 font-mono text-xs text-zinc-300">Why: {a.reasons.join(", ")}</p>
                  ) : null}
                  {a.execution_id ? (
                    <Link href={`/executions/${a.execution_id}`} className="mt-1 inline-block font-mono text-xs underline">
                      Inspect execution, plan and diffs
                    </Link>
                  ) : null}
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <input
                      aria-label="Decision note"
                      placeholder="Note (optional)"
                      value={notes[a.id] ?? ""}
                      onChange={(e) => setNotes((n) => ({ ...n, [a.id]: e.target.value }))}
                      className="min-w-[220px] flex-1 rounded border border-border bg-surface px-2 py-1 font-mono text-xs text-foreground"
                    />
                    {confirming?.id === a.id ? (
                      <>
                        <span className="font-mono text-xs text-foreground">Confirm {confirming.decision}?</span>
                        <Button type="button" variant="primary" loading={busy === a.id}
                                onClick={() => decide(a.id, confirming.decision)}>
                          Yes
                        </Button>
                        <Button type="button" variant="ghost" onClick={() => setConfirming(null)}>
                          No
                        </Button>
                      </>
                    ) : (
                      <>
                        <Button type="button" variant="primary" onClick={() => setConfirming({ id: a.id, decision: "approved" })}>
                          Approve
                        </Button>
                        <Button type="button" variant="danger" onClick={() => setConfirming({ id: a.id, decision: "rejected" })}>
                          Reject
                        </Button>
                      </>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Audit history</CardTitle>
          </CardHeader>
          {history.length === 0 ? (
            <p className="font-mono text-xs text-muted">No decisions yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full font-mono text-xs">
                <thead className="text-left text-muted">
                  <tr>
                    <th className="py-1 pr-3">Status</th>
                    <th className="py-1 pr-3">Operation</th>
                    <th className="py-1 pr-3">Decided by</th>
                    <th className="py-1 pr-3">When</th>
                    <th className="py-1">Note</th>
                  </tr>
                </thead>
                <tbody>
                  {history.map((a) => (
                    <tr key={a.id} className="border-t border-border">
                      <td className="py-1 pr-3">{a.status}</td>
                      <td className="py-1 pr-3">{a.description.slice(0, 60)}</td>
                      <td className="py-1 pr-3">{a.decided_by ?? "-"}</td>
                      <td className="py-1 pr-3">{formatTimestamp(a.decided_at ?? null)}</td>
                      <td className="py-1">{a.decision_note ?? ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>
    </AppShell>
  );
}
