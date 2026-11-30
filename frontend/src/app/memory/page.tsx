"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/layout/AppShell";
import { Card, CardHeader, CardTitle } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { ApiError, meridianApi } from "@/lib/api";
import { formatTimestamp } from "@/lib/formatters";
import type { MemoryEntry, MemoryKind } from "@/lib/types";

const KINDS: MemoryKind[] = [
  "decision", "adr", "architecture", "repository_structure", "api_contract", "convention", "test_instructions",
  "known_bug", "resolved_bug", "tech_debt", "worktree_ownership", "review_finding", "implementation_note",
];

/** Project memory: facts (verified by you) vs proposals (from agents / Meridian), version-aware. */
export default function MemoryPage() {
  const [entries, setEntries] = useState<MemoryEntry[]>([]);
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const [status, setStatus] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [form, setForm] = useState({ kind: "decision" as MemoryKind, title: "", content: "", files: "" });
  const [editing, setEditing] = useState<{ id: string; content: string } | null>(null);

  const load = useCallback(async () => {
    try {
      setError(null);
      const res = await meridianApi.listMemory({ q: q || undefined, kind: kind || undefined, status: status || undefined });
      setEntries(res.entries);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load memory.");
    } finally {
      setLoading(false);
    }
  }, [q, kind, status]);

  useEffect(() => {
    load();
  }, [load]);

  const act = async (fn: () => Promise<unknown>) => {
    try {
      setError(null);
      await fn();
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Action failed.");
    }
  };

  const create = (e: React.FormEvent) => {
    e.preventDefault();
    if (!form.title.trim() || !form.content.trim()) {
      setError("Title and content are required.");
      return;
    }
    act(async () => {
      await meridianApi.createMemory({
        kind: form.kind, title: form.title.trim(), content: form.content.trim(), status: "fact",
        source_files: form.files.split(",").map((f) => f.trim()).filter(Boolean),
      });
      setForm({ ...form, title: "", content: "", files: "" });
    });
  };

  const inputCls = "rounded border border-border bg-background px-2 py-1 font-mono text-xs text-foreground";

  return (
    <AppShell title="Memory">
      <div className="space-y-6">
        <div>
          <h2 className="text-lg font-semibold tracking-tight text-foreground">Project Memory</h2>
          <p className="text-xs text-muted">
            Facts are verified by you. Proposals come from agents and completed tasks. Entries whose source files
            changed since they were written are flagged; the current code always wins.
          </p>
        </div>
        {error ? (
          <p role="alert" className="rounded border border-zinc-500 bg-zinc-900 px-3 py-2 font-mono text-xs">{error}</p>
        ) : null}

        <Card>
          <div className="flex flex-wrap gap-2">
            <input aria-label="Search memory" placeholder="Search…" value={q} onChange={(e) => setQ(e.target.value)}
                   className={`${inputCls} min-w-[220px] flex-1`} />
            <select aria-label="Kind" value={kind} onChange={(e) => setKind(e.target.value)} className={inputCls}>
              <option value="">all kinds</option>
              {KINDS.map((k) => <option key={k} value={k}>{k}</option>)}
            </select>
            <select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)} className={inputCls}>
              <option value="">all active</option>
              <option value="fact">fact</option>
              <option value="proposal">proposal</option>
              <option value="outdated">outdated</option>
              <option value="superseded">superseded</option>
            </select>
          </div>
        </Card>

        <Card>
          <CardHeader><CardTitle>Entries ({entries.length})</CardTitle></CardHeader>
          {loading ? <p className="font-mono text-xs text-muted">Loading…</p> : entries.length === 0 ? (
            <EmptyState title="No entries" description="Nothing matches. Add a fact below, or let completed tasks propose some." />
          ) : (
            <ul className="space-y-3">
              {entries.map((m) => (
                <li key={m.id} className="rounded border border-border bg-background p-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant={m.status === "fact" ? "solid" : "outline"}>{m.status}</Badge>
                    <Badge variant="muted">{m.kind}</Badge>
                    {m.freshness === "possibly_outdated" ? <Badge variant="danger">possibly outdated</Badge> : null}
                    <span className="font-mono text-xs text-foreground">{m.title}</span>
                    <span className="ml-auto font-mono text-[11px] text-muted">
                      {m.author} · {formatTimestamp(m.updated_at)}{m.git_commit ? ` · ${m.git_commit.slice(0, 8)}` : ""}
                    </span>
                  </div>
                  {editing?.id === m.id ? (
                    <div className="mt-2 space-y-2">
                      <textarea aria-label="New version" value={editing.content}
                                onChange={(e) => setEditing({ id: m.id, content: e.target.value })}
                                className={`${inputCls} h-24 w-full`} />
                      <div className="flex gap-2">
                        <Button type="button" variant="primary" onClick={() => act(async () => {
                          await meridianApi.supersedeMemory(m.id, { content: editing.content, status: "fact" });
                          setEditing(null);
                        })}>Save new version</Button>
                        <Button type="button" variant="ghost" onClick={() => setEditing(null)}>Cancel</Button>
                      </div>
                    </div>
                  ) : (
                    <p className="mt-2 whitespace-pre-wrap text-sm text-zinc-300">{m.content}</p>
                  )}
                  {m.source_files.length ? (
                    <p className="mt-1 font-mono text-[11px] text-muted">files: {m.source_files.join(", ")}</p>
                  ) : null}
                  {m.status !== "superseded" && editing?.id !== m.id ? (
                    <div className="mt-2 flex flex-wrap gap-2">
                      {m.status !== "fact" ? (
                        <Button type="button" variant="secondary" onClick={() => act(() => meridianApi.updateMemory(m.id, { status: "fact" }))}>
                          Promote to fact
                        </Button>
                      ) : null}
                      {m.status !== "outdated" ? (
                        <Button type="button" variant="ghost" onClick={() => act(() => meridianApi.updateMemory(m.id, { status: "outdated" }))}>
                          Mark outdated
                        </Button>
                      ) : null}
                      <Button type="button" variant="ghost" onClick={() => setEditing({ id: m.id, content: m.content })}>
                        New version
                      </Button>
                    </div>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card>
          <CardHeader><CardTitle>Add a fact</CardTitle></CardHeader>
          <form onSubmit={create} className="space-y-2">
            <div className="flex flex-wrap gap-2">
              <select aria-label="New entry kind" value={form.kind}
                      onChange={(e) => setForm({ ...form, kind: e.target.value as MemoryKind })} className={inputCls}>
                {KINDS.map((k) => <option key={k} value={k}>{k}</option>)}
              </select>
              <input aria-label="Title" placeholder="Title" value={form.title}
                     onChange={(e) => setForm({ ...form, title: e.target.value })} className={`${inputCls} flex-1`} />
            </div>
            <textarea aria-label="Content" placeholder="Content" value={form.content}
                      onChange={(e) => setForm({ ...form, content: e.target.value })} className={`${inputCls} h-20 w-full`} />
            <input aria-label="Source files" placeholder="Source files (comma separated, repo-relative)" value={form.files}
                   onChange={(e) => setForm({ ...form, files: e.target.value })} className={`${inputCls} w-full`} />
            <Button type="submit" variant="primary">Save fact</Button>
          </form>
        </Card>
      </div>
    </AppShell>
  );
}
