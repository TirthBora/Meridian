"use client";

import React, { useEffect, useState } from "react";
import { AppShell } from "@/components/layout/AppShell";
import { Card, CardHeader, CardTitle } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { ApiError, meridianApi } from "@/lib/api";
import { formatTimestamp } from "@/lib/formatters";
import type { AgentId, SharedContextEntry } from "@/lib/types";

const AGENTS: AgentId[] = ["claude", "gemini", "antigravity"];

export default function ContextBusPage() {
  const [entries, setEntries] = useState<SharedContextEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // New context form state
  const [showComposer, setShowComposer] = useState(false);
  const [authorAgent, setAuthorAgent] = useState<AgentId>("antigravity");
  const [topic, setTopic] = useState("");
  const [content, setContent] = useState("");
  const [executionId, setExecutionId] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [composerError, setComposerError] = useState<string | null>(null);

  const loadEntries = async () => {
    try {
      setLoading(true);
      setError(null);
      const res = await meridianApi.listContext();
      setEntries(res.entries);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Failed to load shared context entries."
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadEntries();
  }, []);

  const handleSubmitEntry = async (e: React.FormEvent) => {
    e.preventDefault();
    setComposerError(null);

    if (!topic.trim()) {
      setComposerError("Topic is required.");
      return;
    }
    if (!content.trim()) {
      setComposerError("Content cannot be empty.");
      return;
    }

    setSubmitting(true);
    try {
      const created = await meridianApi.createContextEntry({
        execution_id: executionId.trim() ? executionId.trim() : null,
        author_agent: authorAgent,
        topic: topic.trim(),
        content: content.trim(),
      });
      setEntries((prev) => [created, ...prev]);
      setShowComposer(false);
      setTopic("");
      setContent("");
      setExecutionId("");
    } catch (err) {
      setComposerError(
        err instanceof ApiError ? err.message : "Failed to broadcast context entry."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AppShell title="Shared Context Bus">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold tracking-tight text-foreground">
            Inter-Agent Context Bus
          </h2>
          <p className="text-xs text-muted">
            Shared persistent communication bus across Claude Pro, Gemini, and Antigravity.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            variant="primary"
            onClick={() => setShowComposer((prev) => !prev)}
          >
            {showComposer ? "Close Composer" : "Broadcast Entry"}
          </Button>
          <Button variant="secondary" onClick={loadEntries} disabled={loading}>
            {loading ? "Refreshing..." : "Refresh"}
          </Button>
        </div>
      </div>

      {/* Composer Card */}
      {showComposer && (
        <Card className="border-zinc-700 bg-surface">
          <CardHeader>
            <CardTitle>Broadcast Shared Context Entry</CardTitle>
          </CardHeader>

          <form onSubmit={handleSubmitEntry} className="space-y-4">
            {composerError && (
              <div className="rounded border border-zinc-500 bg-zinc-900 px-3 py-2 font-mono text-xs text-zinc-100">
                {composerError}
              </div>
            )}

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <div className="space-y-1.5">
                <label className="block font-mono text-[11px] uppercase tracking-wider text-muted">
                  Author Agent
                </label>
                <select
                  value={authorAgent}
                  onChange={(e) => setAuthorAgent(e.target.value as AgentId)}
                  className="h-9 w-full rounded border border-border bg-background px-3 font-mono text-xs text-foreground focus:border-zinc-500 focus:outline-none"
                >
                  {AGENTS.map((a) => (
                    <option key={a} value={a}>
                      {a}
                    </option>
                  ))}
                </select>
              </div>

              <div className="space-y-1.5">
                <label className="block font-mono text-[11px] uppercase tracking-wider text-muted">
                  Topic / Channel
                </label>
                <input
                  type="text"
                  value={topic}
                  onChange={(e) => setTopic(e.target.value)}
                  placeholder="e.g. api-contracts, security-remediation"
                  className="h-9 w-full rounded border border-border bg-background px-3 font-mono text-xs text-foreground focus:border-zinc-500 focus:outline-none"
                />
              </div>

              <div className="space-y-1.5">
                <label className="block font-mono text-[11px] uppercase tracking-wider text-muted">
                  Execution ID (Optional)
                </label>
                <input
                  type="text"
                  value={executionId}
                  onChange={(e) => setExecutionId(e.target.value)}
                  placeholder="Associated execution UUID"
                  className="h-9 w-full rounded border border-border bg-background px-3 font-mono text-xs text-foreground focus:border-zinc-500 focus:outline-none"
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="block font-mono text-[11px] uppercase tracking-wider text-muted">
                Context Payload / Knowledge
              </label>
              <textarea
                rows={4}
                value={content}
                onChange={(e) => setContent(e.target.value)}
                placeholder="Share architectural decisions, verified endpoints, or integration status..."
                className="w-full rounded border border-border bg-background p-3 font-mono text-xs text-foreground focus:border-zinc-500 focus:outline-none"
              />
            </div>

            <div className="flex items-center justify-end gap-2 pt-2">
              <Button
                type="button"
                variant="ghost"
                onClick={() => setShowComposer(false)}
              >
                Cancel
              </Button>
              <Button type="submit" variant="primary" disabled={submitting}>
                {submitting ? "Broadcasting..." : "Broadcast Entry"}
              </Button>
            </div>
          </form>
        </Card>
      )}

      {error ? (
        <Card className="border-zinc-700 bg-zinc-900/60">
          <p className="font-mono text-xs text-zinc-300">{error}</p>
        </Card>
      ) : null}

      {/* Entries Timeline */}
      {entries.length === 0 && !loading ? (
        <EmptyState
          title="Context Bus Empty"
          description="Broadcast knowledge or status updates across agents using the composer above."
        />
      ) : (
        <div className="space-y-3">
          {entries.map((entry) => (
            <Card key={entry.id} className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2">
                <div className="flex items-center gap-2 font-mono text-xs">
                  <Badge variant="outline">{entry.author_agent}</Badge>
                  <span className="font-semibold text-foreground">
                    #{entry.topic}
                  </span>
                  {entry.execution_id ? (
                    <span className="text-subtle">
                      (Execution: {entry.execution_id.slice(0, 8)})
                    </span>
                  ) : null}
                </div>
                <span className="font-mono text-[11px] text-muted">
                  {formatTimestamp(entry.created_at)}
                </span>
              </div>
              <p className="font-mono text-xs text-foreground whitespace-pre-wrap">
                {entry.content}
              </p>
            </Card>
          ))}
        </div>
      )}
    </AppShell>
  );
}
