"use client";

import React, { useEffect, useState } from "react";
import { AppShell } from "@/components/layout/AppShell";
import { Card, CardHeader, CardTitle } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { ApiError, meridianApi } from "@/lib/api";
import { formatTimestamp } from "@/lib/formatters";
import type {
  AgentId,
  CreateReviewRequest,
  ReviewDecision,
  ReviewRecord,
} from "@/lib/types";

const AGENTS: AgentId[] = ["claude", "gemini", "antigravity"];

export default function ReviewsPage() {
  const [reviews, setReviews] = useState<ReviewRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [decisionFilter, setDecisionFilter] = useState<ReviewDecision | "all">(
    "all"
  );
  const [reviewerFilter, setReviewerFilter] = useState<AgentId | "all">("all");

  // Review submission dialog state
  const [showSubmitModal, setShowSubmitModal] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);
  const [executionId, setExecutionId] = useState("");
  const [stepId, setStepId] = useState("");
  const [authorAgent, setAuthorAgent] = useState<AgentId>("claude");
  const [reviewerAgent, setReviewerAgent] = useState<AgentId>("gemini");
  const [decision, setDecision] = useState<ReviewDecision>("approved");
  const [summary, setSummary] = useState("");
  const [findingMsg, setFindingMsg] = useState("");

  const loadReviews = async () => {
    try {
      setLoading(true);
      setError(null);
      const params: {
        decision?: ReviewDecision;
        reviewer_agent?: AgentId;
      } = {};
      if (decisionFilter !== "all") params.decision = decisionFilter;
      if (reviewerFilter !== "all") params.reviewer_agent = reviewerFilter;

      const res = await meridianApi.listReviews(params);
      setReviews(res.reviews);
      setTotal(res.total);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Failed to load cross-reviews."
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadReviews();
  }, [decisionFilter, reviewerFilter]);

  const handleSubmitReview = async (e: React.FormEvent) => {
    e.preventDefault();
    setModalError(null);

    if (!executionId.trim()) {
      setModalError("Execution ID is required.");
      return;
    }

    if (authorAgent === reviewerAgent) {
      setModalError(
        "Cross-review invariant: reviewer agent must differ from author agent."
      );
      return;
    }

    if (!summary.trim()) {
      setModalError("Summary description is required.");
      return;
    }

    setSubmitting(true);
    try {
      const payload: CreateReviewRequest = {
        execution_id: executionId.trim(),
        step_id: stepId.trim() ? stepId.trim() : null, // Explicit null support!
        author_agent: authorAgent,
        reviewer_agent: reviewerAgent,
        decision,
        summary: summary.trim(),
        findings: findingMsg.trim()
          ? [
              {
                severity: "info",
                message: findingMsg.trim(),
              },
            ]
          : [],
      };

      const created = await meridianApi.createReview(payload);
      setReviews((prev) => [created, ...prev]);
      setTotal((prev) => prev + 1);
      setShowSubmitModal(false);
      setSummary("");
      setFindingMsg("");
      setExecutionId("");
      setStepId("");
    } catch (err) {
      setModalError(
        err instanceof ApiError ? err.message : "Failed to submit review."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AppShell title="Cross-Reviews">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold tracking-tight text-foreground">
            Multi-Agent Cross-Review Board
          </h2>
          <p className="text-xs text-muted">
            Mandatory independent reviews between Claude Pro, Gemini, and Antigravity.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            variant="primary"
            onClick={() => setShowSubmitModal((prev) => !prev)}
          >
            {showSubmitModal ? "Close Form" : "Submit Review"}
          </Button>
          <Button variant="secondary" onClick={loadReviews} disabled={loading}>
            {loading ? "Refreshing..." : "Refresh"}
          </Button>
        </div>
      </div>

      {/* Submit Review Form */}
      {showSubmitModal && (
        <Card className="border-zinc-700 bg-surface">
          <CardHeader>
            <CardTitle>Submit Independent Cross-Review</CardTitle>
          </CardHeader>

          <form onSubmit={handleSubmitReview} className="space-y-4">
            {modalError && (
              <div className="rounded border border-zinc-500 bg-zinc-900 px-3 py-2 font-mono text-xs text-zinc-100">
                {modalError}
              </div>
            )}

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <label className="block font-mono text-[11px] uppercase tracking-wider text-muted">
                  Execution ID
                </label>
                <input
                  type="text"
                  value={executionId}
                  onChange={(e) => setExecutionId(e.target.value)}
                  placeholder="UUID of target execution"
                  className="h-9 w-full rounded border border-border bg-background px-3 font-mono text-xs text-foreground focus:border-zinc-500 focus:outline-none"
                />
              </div>

              <div className="space-y-1.5">
                <label className="block font-mono text-[11px] uppercase tracking-wider text-muted">
                  Step ID (Optional)
                </label>
                <input
                  type="text"
                  value={stepId}
                  onChange={(e) => setStepId(e.target.value)}
                  placeholder="Leave empty for overall execution review"
                  className="h-9 w-full rounded border border-border bg-background px-3 font-mono text-xs text-foreground focus:border-zinc-500 focus:outline-none"
                />
              </div>
            </div>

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
                  Reviewer Agent
                </label>
                <select
                  value={reviewerAgent}
                  onChange={(e) => setReviewerAgent(e.target.value as AgentId)}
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
                  Decision
                </label>
                <select
                  value={decision}
                  onChange={(e) => setDecision(e.target.value as ReviewDecision)}
                  className="h-9 w-full rounded border border-border bg-background px-3 font-mono text-xs text-foreground focus:border-zinc-500 focus:outline-none"
                >
                  <option value="approved">Approved</option>
                  <option value="changes_requested">Changes Requested</option>
                  <option value="rejected">Rejected</option>
                  <option value="pending">Pending</option>
                </select>
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="block font-mono text-[11px] uppercase tracking-wider text-muted">
                Review Summary
              </label>
              <textarea
                rows={3}
                value={summary}
                onChange={(e) => setSummary(e.target.value)}
                placeholder="Detail verification results, test results, and contracts checked..."
                className="w-full rounded border border-border bg-background p-3 font-mono text-xs text-foreground focus:border-zinc-500 focus:outline-none"
              />
            </div>

            <div className="space-y-1.5">
              <label className="block font-mono text-[11px] uppercase tracking-wider text-muted">
                Optional Finding / Note
              </label>
              <input
                type="text"
                value={findingMsg}
                onChange={(e) => setFindingMsg(e.target.value)}
                placeholder="e.g. Verified path isolation and sanitized environment allowlist"
                className="h-9 w-full rounded border border-border bg-background px-3 font-mono text-xs text-foreground focus:border-zinc-500 focus:outline-none"
              />
            </div>

            <div className="flex items-center justify-end gap-2 pt-2">
              <Button
                type="button"
                variant="ghost"
                onClick={() => setShowSubmitModal(false)}
              >
                Cancel
              </Button>
              <Button type="submit" variant="primary" disabled={submitting}>
                {submitting ? "Submitting..." : "Submit Review"}
              </Button>
            </div>
          </form>
        </Card>
      )}

      {/* Filter Bar */}
      <div className="flex flex-wrap items-center gap-3 rounded-lg border border-border bg-surface/50 p-3">
        <div className="flex items-center gap-2">
          <label
            htmlFor="filter-decision"
            className="font-mono text-[11px] uppercase tracking-wider text-muted"
          >
            Decision:
          </label>
          <select
            id="filter-decision"
            value={decisionFilter}
            onChange={(e) =>
              setDecisionFilter(e.target.value as ReviewDecision | "all")
            }
            className="h-8 rounded border border-border bg-background px-2 font-mono text-xs text-foreground focus:border-zinc-500 focus:outline-none"
          >
            <option value="all">All decisions</option>
            <option value="approved">Approved</option>
            <option value="changes_requested">Changes Requested</option>
            <option value="rejected">Rejected</option>
            <option value="pending">Pending</option>
          </select>
        </div>

        <div className="flex items-center gap-2">
          <label
            htmlFor="filter-reviewer"
            className="font-mono text-[11px] uppercase tracking-wider text-muted"
          >
            Reviewer:
          </label>
          <select
            id="filter-reviewer"
            value={reviewerFilter}
            onChange={(e) =>
              setReviewerFilter(e.target.value as AgentId | "all")
            }
            className="h-8 rounded border border-border bg-background px-2 font-mono text-xs text-foreground focus:border-zinc-500 focus:outline-none"
          >
            <option value="all">All reviewers</option>
            <option value="claude">Claude</option>
            <option value="gemini">Gemini</option>
            <option value="antigravity">Antigravity</option>
          </select>
        </div>

        <div className="ml-auto font-mono text-xs text-muted">
          Showing {reviews.length} of {total} reviews
        </div>
      </div>

      {error ? (
        <Card className="border-zinc-700 bg-zinc-900/60">
          <p className="font-mono text-xs text-zinc-300">{error}</p>
        </Card>
      ) : null}

      {/* Reviews List */}
      {reviews.length === 0 && !loading ? (
        <EmptyState
          title="No Reviews Found"
          description="Cross-reviews generated during pipeline or cross-review executions will appear here."
        />
      ) : (
        <div className="space-y-4">
          {reviews.map((rev) => (
            <Card key={rev.id} className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
                <div className="flex items-center gap-2 font-mono text-xs">
                  <Badge variant="outline">{rev.author_agent}</Badge>
                  <span className="text-subtle">reviewed by</span>
                  <Badge variant="solid">{rev.reviewer_agent}</Badge>
                  <span className="text-subtle">|</span>
                  <span className="text-muted">
                    Execution: {rev.execution_id.slice(0, 8)}
                  </span>
                  {rev.step_id ? (
                    <span className="text-subtle">
                      (Step {rev.step_id.slice(0, 6)})
                    </span>
                  ) : (
                    <span className="text-subtle">(Overall Execution)</span>
                  )}
                </div>

                <div className="flex items-center gap-3">
                  <span className="font-mono text-[11px] text-subtle">
                    {formatTimestamp(rev.created_at)}
                  </span>
                  <Badge
                    variant={
                      rev.decision === "approved"
                        ? "solid"
                        : rev.decision === "changes_requested"
                        ? "muted"
                        : "outline"
                    }
                  >
                    {rev.decision}
                  </Badge>
                </div>
              </div>

              <p className="font-mono text-xs text-foreground">{rev.summary}</p>

              {rev.findings && rev.findings.length > 0 && (
                <div className="space-y-1.5 pt-2">
                  <span className="font-mono text-[11px] uppercase tracking-wider text-muted">
                    Findings:
                  </span>
                  {rev.findings.map((f, i) => (
                    <div
                      key={i}
                      className="rounded border border-border bg-background px-3 py-2 font-mono text-xs text-muted"
                    >
                      <Badge variant="outline" className="mr-2">
                        {f.severity}
                      </Badge>
                      {f.file ? `${f.file}:${f.line ?? 1} — ` : ""}
                      {f.message}
                    </div>
                  ))}
                </div>
              )}
            </Card>
          ))}
        </div>
      )}
    </AppShell>
  );
}
