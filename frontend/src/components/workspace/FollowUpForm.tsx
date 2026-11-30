"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/Button";
import { ApiError, meridianApi } from "@/lib/api";
import type { AgentId, PermissionProfile } from "@/lib/types";

export interface FollowUpFormProps {
  executionId: string;
  /** Agents with a completed step in this execution (follow-up targets). */
  agents: AgentId[];
}

/** Send a further instruction to one agent; resumes its CLI session when available. */
export function FollowUpForm({ executionId, agents }: FollowUpFormProps) {
  const router = useRouter();
  const [agent, setAgent] = useState<AgentId | "">(agents[0] ?? "");
  const [instruction, setInstruction] = useState("");
  const [profile, setProfile] = useState<PermissionProfile>("read_only");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (agents.length === 0) return null;

  const submit = async () => {
    if (!agent || !instruction.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const res = await meridianApi.followUp(executionId, agent, instruction.trim(), profile);
      router.push(`/executions/${res.execution_id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Follow-up failed.");
      setBusy(false);
    }
  };

  return (
    <section className="space-y-2" data-testid="follow-up">
      <h3 className="font-mono text-xs font-semibold uppercase tracking-wider text-muted">
        Follow-up instruction
      </h3>
      <p className="font-mono text-[11px] text-subtle">
        Continues the agent&apos;s CLI session (--resume) when it reported one, so earlier context is not re-sent.
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <select
          aria-label="Follow-up agent"
          value={agent}
          onChange={(e) => setAgent(e.target.value as AgentId)}
          className="rounded border border-border bg-background px-2 py-1 font-mono text-xs text-foreground"
        >
          {agents.map((a) => (
            <option key={a} value={a}>
              {a}
            </option>
          ))}
        </select>
        <select
          aria-label="Follow-up permissions"
          value={profile}
          onChange={(e) => setProfile(e.target.value as PermissionProfile)}
          className="rounded border border-border bg-background px-2 py-1 font-mono text-xs text-foreground"
        >
          <option value="read_only">read-only</option>
          <option value="workspace_edit">may edit its worktree</option>
        </select>
        <input
          aria-label="Follow-up instruction"
          value={instruction}
          onChange={(e) => setInstruction(e.target.value)}
          placeholder="e.g. Now add tests for the edge case you mentioned"
          className="min-w-[16rem] flex-1 rounded border border-border bg-background px-2 py-1 font-mono text-xs text-foreground"
        />
        <Button size="sm" variant="primary" disabled={busy || !instruction.trim()} onClick={submit}>
          {busy ? "Sending..." : "Send"}
        </Button>
      </div>
      {error ? <p className="font-mono text-[11px] text-zinc-400">{error}</p> : null}
    </section>
  );
}
