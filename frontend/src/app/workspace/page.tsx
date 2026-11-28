"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { AppShell } from "@/components/layout/AppShell";
import { Card, CardHeader, CardTitle } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { ModePreview } from "@/components/workspace/ModePreview";
import { ApiError, meridianApi } from "@/lib/api";
import type { AgentId, ExecutionMode } from "@/lib/types";

const MODES: { id: ExecutionMode; label: string; description: string }[] = [
  {
    id: "single",
    label: "Single",
    description: "Run on one primary agent",
  },
  {
    id: "parallel",
    label: "Parallel",
    description: "Fan out across selected agents simultaneously",
  },
  {
    id: "pipeline",
    label: "Pipeline",
    description: "Chain output sequentially between agents",
  },
  {
    id: "cross_review",
    label: "Cross-Review",
    description: "Primary agent implements, separate agent reviews",
  },
  {
    id: "consensus",
    label: "Consensus",
    description: "Multiple proposals synthesized by primary agent",
  },
];

const AGENTS: AgentId[] = ["claude", "gemini", "antigravity"];

export default function WorkspacePage() {
  const router = useRouter();
  const [title, setTitle] = useState("");
  const [prompt, setPrompt] = useState("");
  const [mode, setMode] = useState<ExecutionMode>("cross_review");
  const [primaryAgent, setPrimaryAgent] = useState<AgentId>("claude");
  const [reviewerAgent, setReviewerAgent] = useState<AgentId>("gemini");
  const [targetAgents, setTargetAgents] = useState<AgentId[]>([
    "claude",
    "gemini",
  ]);
  const [autoStart, setAutoStart] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const toggleTargetAgent = (agent: AgentId) => {
    setTargetAgents((prev) =>
      prev.includes(agent) ? prev.filter((a) => a !== agent) : [...prev, agent]
    );
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (!title.trim() || !prompt.trim()) {
      setError("Title and prompt are required.");
      return;
    }

    if (mode === "cross_review" && primaryAgent === reviewerAgent) {
      setError(
        "Cross-review invariant: reviewer agent must differ from primary agent."
      );
      return;
    }

    setSubmitting(true);
    try {
      const response = await meridianApi.createTask({
        title: title.trim(),
        prompt: prompt.trim(),
        mode,
        primary_agent: primaryAgent,
        reviewer_agent: mode === "cross_review" ? reviewerAgent : null,
        target_agents:
          targetAgents.length > 0 ? targetAgents : [primaryAgent],
        auto_start: autoStart,
        metadata: {},
      });
      router.push(`/executions/${response.execution.id}`);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Failed to submit task."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AppShell title="Workspace">
      <div>
        <h2 className="text-lg font-semibold tracking-tight text-foreground">
          Task Orchestration Workspace
        </h2>
        <p className="text-xs text-muted">
          Configure execution mode, assign agents, and launch orchestrated runs.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>New Task Specification</CardTitle>
          </CardHeader>

          <form onSubmit={handleSubmit} className="space-y-5">
            {error ? (
              <div className="rounded border border-zinc-500 bg-zinc-900 px-3 py-2 font-mono text-xs text-zinc-100">
                {error}
              </div>
            ) : null}

            <div className="space-y-1.5">
              <label
                htmlFor="task-title"
                className="block font-mono text-[11px] uppercase tracking-wider text-muted"
              >
                Task Title
              </label>
              <input
                id="task-title"
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g. Implement /health endpoint with DB check"
                className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs text-foreground placeholder:text-subtle focus:border-zinc-500 focus:outline-none"
              />
            </div>

            <div className="space-y-1.5">
              <label
                htmlFor="task-prompt"
                className="block font-mono text-[11px] uppercase tracking-wider text-muted"
              >
                Prompt / Instructions
              </label>
              <textarea
                id="task-prompt"
                rows={5}
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder="Describe acceptance criteria, target files, and constraints..."
                className="w-full rounded-md border border-border bg-background p-3 font-mono text-xs text-foreground placeholder:text-subtle focus:border-zinc-500 focus:outline-none"
              />
            </div>

            <div className="space-y-2">
              <span className="block font-mono text-[11px] uppercase tracking-wider text-muted">
                Execution Mode
              </span>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                {MODES.map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => setMode(m.id)}
                    className={`rounded-md border p-3 text-left transition-colors ${
                      mode === m.id
                        ? "border-zinc-200 bg-zinc-900 text-foreground"
                        : "border-border bg-background text-muted hover:border-border-strong"
                    }`}
                  >
                    <div className="font-mono text-xs font-semibold">
                      {m.label}
                    </div>
                    <div className="mt-1 text-[11px] text-subtle">
                      {m.description}
                    </div>
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <label
                  htmlFor="primary-agent"
                  className="block font-mono text-[11px] uppercase tracking-wider text-muted"
                >
                  Primary Agent
                </label>
                <select
                  id="primary-agent"
                  value={primaryAgent}
                  onChange={(e) => setPrimaryAgent(e.target.value as AgentId)}
                  className="h-9 w-full rounded-md border border-border bg-background px-3 font-mono text-xs text-foreground focus:border-zinc-500 focus:outline-none"
                >
                  {AGENTS.map((a) => (
                    <option key={a} value={a}>
                      {a}
                    </option>
                  ))}
                </select>
              </div>

              {mode === "cross_review" ? (
                <div className="space-y-1.5">
                  <label
                    htmlFor="reviewer-agent"
                    className="block font-mono text-[11px] uppercase tracking-wider text-muted"
                  >
                    Reviewer Agent
                  </label>
                  <select
                    id="reviewer-agent"
                    value={reviewerAgent}
                    onChange={(e) =>
                      setReviewerAgent(e.target.value as AgentId)
                    }
                    className="h-9 w-full rounded-md border border-border bg-background px-3 font-mono text-xs text-foreground focus:border-zinc-500 focus:outline-none"
                  >
                    {AGENTS.map((a) => (
                      <option key={a} value={a}>
                        {a}
                      </option>
                    ))}
                  </select>
                </div>
              ) : null}
            </div>

            {mode === "parallel" ||
            mode === "pipeline" ||
            mode === "consensus" ? (
              <div className="space-y-2">
                <span className="block font-mono text-[11px] uppercase tracking-wider text-muted">
                  Target Agents
                </span>
                <div className="flex flex-wrap gap-2">
                  {AGENTS.map((agent) => {
                    const selected = targetAgents.includes(agent);
                    return (
                      <button
                        key={agent}
                        type="button"
                        onClick={() => toggleTargetAgent(agent)}
                        className={`rounded border px-3 py-1.5 font-mono text-xs transition-colors ${
                          selected
                            ? "border-zinc-200 bg-zinc-100 text-zinc-950 font-semibold"
                            : "border-border bg-background text-muted hover:border-border-strong"
                        }`}
                      >
                        {agent}
                      </button>
                    );
                  })}
                </div>
              </div>
            ) : null}

            <div className="flex items-center justify-between border-t border-border pt-4">
              <label className="flex items-center gap-2 font-mono text-xs text-muted">
                <input
                  type="checkbox"
                  checked={autoStart}
                  onChange={(e) => setAutoStart(e.target.checked)}
                  className="h-3.5 w-3.5 rounded border-border bg-background accent-zinc-100"
                />
                Auto-start execution immediately
              </label>

              <Button type="submit" variant="primary" loading={submitting}>
                Dispatch Task
              </Button>
            </div>
          </form>
        </Card>

        <ModePreview
          mode={mode}
          primaryAgent={primaryAgent}
          reviewerAgent={reviewerAgent}
          targetAgents={targetAgents}
        />
      </div>
    </AppShell>
  );
}
