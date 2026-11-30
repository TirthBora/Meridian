"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { AppShell } from "@/components/layout/AppShell";
import { Card, CardHeader, CardTitle } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { ModePreview } from "@/components/workspace/ModePreview";
import { PlanPreviewPanel } from "@/components/workspace/PlanPreviewPanel";
import { ApiError, meridianApi } from "@/lib/api";
import type {
  AgentId,
  AgentSummary,
  CreateTaskRequest,
  ExecutionMode,
  PermissionProfile,
  PlanPreview,
} from "@/lib/types";

const MODES: { id: ExecutionMode; label: string; description: string }[] = [
  {
    id: "auto",
    label: "Auto",
    description: "Meridian analyses the task and picks mode and agents by role (preview shows why)",
  },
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
    description: "Independent analyses; primary reports agreements & disagreements",
  },
  {
    id: "collaborative",
    label: "Collaborative",
    description: "Primary plans, each agent does its part, primary integrates",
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
  const [permissionProfile, setPermissionProfile] = useState<PermissionProfile>("read_only");
  const [reviseAfterReview, setReviseAfterReview] = useState(true);
  const [requireApproval, setRequireApproval] = useState(false);
  const [reviewRounds, setReviewRounds] = useState(1);
  const [verifyTests, setVerifyTests] = useState(false);
  const [preview, setPreview] = useState<PlanPreview | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [paused, setPaused] = useState<Record<string, string>>({});
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Paused agents (e.g. Antigravity while its quota is exhausted) stay visible
  // but cannot be selected; the backend refuses them as well.
  useEffect(() => {
    meridianApi
      .listAgents()
      .then(({ agents }: { agents: AgentSummary[] }) => {
        const map: Record<string, string> = {};
        for (const a of agents) if (a.paused) map[a.id] = a.paused_reason ?? "paused";
        setPaused(map);
        setTargetAgents((prev) => prev.filter((a) => !map[a]));
      })
      .catch(() => undefined);
  }, []);
  const agentLabel = (a: AgentId) => (paused[a] ? `${a} (paused: ${paused[a]})` : a);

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
      // The backend re-validates everything; this is only the user's request.
      const response = await meridianApi.createTask(buildPayload());
      router.push(`/executions/${response.execution.id}`);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Failed to submit task."
      );
    } finally {
      setSubmitting(false);
    }
  };

  function buildPayload(): CreateTaskRequest {
    const isAuto = mode === "auto";
    return {
      title: title.trim(),
      prompt: prompt.trim(),
      mode,
      primary_agent: isAuto ? null : primaryAgent,
      reviewer_agent: mode === "cross_review" ? reviewerAgent : null,
      target_agents: isAuto ? [] : targetAgents.length > 0 ? targetAgents : [primaryAgent],
      auto_start: autoStart,
      metadata: {},
      permission_profile: permissionProfile,
      revise_after_review: mode === "cross_review" ? reviseAfterReview : false,
      require_approval: requireApproval,
      review_rounds: reviewRounds,
      verify_tests: permissionProfile === "workspace_edit" ? verifyTests : false,
    };
  }

  const handlePreview = async () => {
    setError(null);
    if (!title.trim() || !prompt.trim()) {
      setError("Title and prompt are required for a preview.");
      return;
    }
    setPreviewing(true);
    try {
      setPreview(await meridianApi.previewPlan(buildPayload()));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to preview the plan.");
    } finally {
      setPreviewing(false);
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
                    <option key={a} value={a} disabled={!!paused[a]}>
                      {agentLabel(a)}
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
                      <option key={a} value={a} disabled={!!paused[a]}>
                        {agentLabel(a)}
                      </option>
                    ))}
                  </select>
                </div>
              ) : null}
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <label
                  htmlFor="permission-profile"
                  className="block font-mono text-[11px] uppercase tracking-wider text-muted"
                >
                  Agent Permissions
                </label>
                <select
                  id="permission-profile"
                  value={permissionProfile}
                  onChange={(e) => setPermissionProfile(e.target.value as PermissionProfile)}
                  className="h-9 w-full rounded-md border border-border bg-background px-3 font-mono text-xs text-foreground focus:border-zinc-500 focus:outline-none"
                >
                  <option value="read_only">Read-only (analyse, answer; no file edits)</option>
                  <option value="workspace_edit">Edit own worktree + run tests</option>
                </select>
                <p className="font-mono text-[11px] text-subtle">
                  Commits, merges and installs need approval; pushes, resets and deletions are always blocked.
                </p>
              </div>
              <div className="space-y-2 pt-5">
                {mode === "cross_review" ? (
                  <label className="flex items-center gap-2 font-mono text-xs text-muted">
                    <input
                      type="checkbox"
                      checked={reviseAfterReview}
                      onChange={(e) => setReviseAfterReview(e.target.checked)}
                      className="h-3.5 w-3.5 rounded border-border bg-background accent-zinc-100"
                    />
                    Author evaluates findings, fixes valid ones, re-tests
                  </label>
                ) : null}
                {mode === "cross_review" && reviseAfterReview ? (
                  <label className="flex items-center gap-2 font-mono text-xs text-muted">
                    Review rounds
                    <select
                      value={reviewRounds}
                      onChange={(e) => setReviewRounds(Number(e.target.value))}
                      className="rounded border border-border bg-background px-2 py-0.5 text-xs text-foreground"
                      aria-label="Maximum revise and verify rounds"
                    >
                      {[1, 2, 3].map((n) => (
                        <option key={n} value={n}>
                          {n}
                        </option>
                      ))}
                    </select>
                  </label>
                ) : null}
                {permissionProfile === "workspace_edit" ? (
                  <label className="flex items-center gap-2 font-mono text-xs text-muted">
                    <input
                      type="checkbox"
                      checked={verifyTests}
                      onChange={(e) => setVerifyTests(e.target.checked)}
                      className="h-3.5 w-3.5 rounded border-border bg-background accent-zinc-100"
                    />
                    Meridian runs the affected tests afterwards (fails the run if they fail)
                  </label>
                ) : null}
                <label className="flex items-center gap-2 font-mono text-xs text-muted">
                  <input
                    type="checkbox"
                    checked={requireApproval}
                    onChange={(e) => setRequireApproval(e.target.checked)}
                    className="h-3.5 w-3.5 rounded border-border bg-background accent-zinc-100"
                  />
                  Require my approval before it starts
                </label>
              </div>
            </div>

            {mode === "parallel" ||
            mode === "pipeline" ||
            mode === "consensus" ||
            mode === "collaborative" ? (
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
                        disabled={!!paused[agent]}
                        title={paused[agent] ? `paused: ${paused[agent]}` : undefined}
                        onClick={() => toggleTargetAgent(agent)}
                        className={`rounded border px-3 py-1.5 font-mono text-xs transition-colors ${
                          selected
                            ? "border-zinc-200 bg-zinc-100 text-zinc-950 font-semibold"
                            : "border-border bg-background text-muted hover:border-border-strong"
                        }`}
                      >
                        {agentLabel(agent)}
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

              <div className="flex items-center gap-2">
                <Button type="button" variant="secondary" loading={previewing} onClick={handlePreview}>
                  Preview Plan
                </Button>
                <Button type="submit" variant="primary" loading={submitting}>
                  Dispatch Task
                </Button>
              </div>
            </div>
          </form>
        </Card>

        {preview ? (
          <PlanPreviewPanel preview={preview} onClose={() => setPreview(null)} />
        ) : (
          <ModePreview
            mode={mode}
            primaryAgent={primaryAgent}
            reviewerAgent={reviewerAgent}
            targetAgents={targetAgents}
            reviseAfterReview={reviseAfterReview}
            reviewRounds={reviewRounds}
          />
        )}
      </div>
    </AppShell>
  );
}
