"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Card, CardHeader, CardTitle } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { ApiError, meridianApi } from "@/lib/api";
import type { AgentId, GitConflictsResponse, GitDiffResponse, GitStatusResponse } from "@/lib/types";

/** Read-only worktree ownership / conflict preview. Meridian never merges. */
export function GitSafetyPanel({ target = "develop" }: { target?: string }) {
  const [status, setStatus] = useState<GitStatusResponse | null>(null);
  const [conflicts, setConflicts] = useState<GitConflictsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [diff, setDiff] = useState<GitDiffResponse | null>(null);

  const showDiff = async (agent: string) => {
    setError(null);
    try {
      setDiff(await meridianApi.getGitDiff(agent as AgentId));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load the diff.");
    }
  };

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [s, c] = await Promise.all([meridianApi.getGitStatus(target), meridianApi.getGitConflicts(target)]);
      setStatus(s);
      setConflicts(c);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to inspect worktrees.");
    } finally {
      setLoading(false);
    }
  }, [target]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <Card data-testid="git-safety">
      <CardHeader>
        <CardTitle>Worktrees &amp; Conflicts (vs {target})</CardTitle>
        <Button size="sm" variant="ghost" onClick={load} disabled={loading}>
          {loading ? "Checking..." : "Re-check"}
        </Button>
      </CardHeader>
      {error ? <p className="font-mono text-[11px] text-zinc-400">{error}</p> : null}
      <div className="space-y-2 font-mono text-[11px]">
        {(status?.worktrees ?? []).map((w) => (
          <div key={w.agent_id} className="flex flex-wrap items-center gap-2 border-b border-border pb-2">
            <Badge variant="outline">{w.agent_id}</Badge>
            {w.is_git ? (
              <>
                <span className={w.branch_ok ? "text-foreground" : "text-zinc-300 underline"}>
                  {w.branch ?? "(detached)"} @ {w.head}
                </span>
                {!w.branch_ok ? <Badge variant="solid">expected {w.expected_branch}</Badge> : null}
                <span className="text-subtle">
                  +{w.ahead ?? "?"} / -{w.behind ?? "?"} vs {target}
                </span>
                <span className={w.dirty_count ? "text-zinc-200" : "text-subtle"}>
                  {w.dirty_count} uncommitted
                </span>
                {w.dirty_count ? (
                  <Button size="sm" variant="ghost" onClick={() => showDiff(w.agent_id)}>
                    Diff
                  </Button>
                ) : null}
              </>
            ) : (
              <span className="text-subtle">{w.error}</span>
            )}
          </div>
        ))}
        {conflicts ? (
          <div className="space-y-1 pt-1">
            {conflicts.pairs.map((p) => (
              <div key={`${p.left}|${p.right}`} className="flex flex-wrap gap-2">
                <Badge variant={p.clean ? "outline" : "solid"}>{p.clean ? "clean" : "conflict"}</Badge>
                <span className="text-subtle">
                  {p.left} ⇄ {p.right}
                </span>
                {p.conflicted_files.length ? (
                  <span className="text-foreground">{p.conflicted_files.slice(0, 6).join(", ")}</span>
                ) : null}
                {p.error ? <span className="text-subtle">{p.error}</span> : null}
              </div>
            ))}
            {Object.keys(conflicts.overlapping_uncommitted).length ? (
              <p className="text-zinc-200">
                Same file uncommitted in several worktrees:{" "}
                {Object.entries(conflicts.overlapping_uncommitted)
                  .slice(0, 8)
                  .map(([f, a]) => `${f} (${a.join("+")})`)
                  .join(", ")}
              </p>
            ) : null}
            <p className="text-subtle">{conflicts.note}</p>
          </div>
        ) : null}
      </div>
      {diff ? (
        <div className="mt-3 space-y-1">
          <div className="flex items-center justify-between font-mono text-[11px] text-muted">
            <span>
              {diff.agent} uncommitted changes{diff.truncated ? " (truncated)" : ""}: {diff.note}
            </span>
            <Button size="sm" variant="ghost" onClick={() => setDiff(null)}>
              Close
            </Button>
          </div>
          <pre className="max-h-96 overflow-auto rounded border border-border bg-background p-2 font-mono text-[11px] text-zinc-300">
            {diff.diff || "(no tracked changes)"}
          </pre>
        </div>
      ) : null}
    </Card>
  );
}
