import React from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { buildModeSteps } from "@/components/workspace/ModePreview";
import { PlanPreviewPanel } from "@/components/workspace/PlanPreviewPanel";
import type { PlanPreview } from "@/lib/types";

describe("Phase 5 workspace", () => {
  it("previews a bounded revise/verify loop", () => {
    const steps = buildModeSteps({
      mode: "cross_review",
      primaryAgent: "claude",
      reviewerAgent: "gemini",
      targetAgents: [],
      reviseAfterReview: true,
      reviewRounds: 9,
    });
    expect(steps).toHaveLength(2 + 2 * 3); // capped at 3 rounds
    expect(steps[3]).toMatchObject({ label: "Verification 1", agent: "gemini" });
  });

  it("renders the server plan preview with rationale and approval gate", () => {
    const preview: PlanPreview = {
      mode: "cross_review",
      primary_agent: "claude",
      analysis: {
        kind: "engineering",
        kinds: ["engineering"],
        complexity: "moderate",
        mode: "cross_review",
        primary_agent: "claude",
        reviewer_agent: "gemini",
        target_agents: [],
        revise_after_review: true,
        review_rounds: 1,
        relevant_files: ["backend/x.py"],
        rationale: ["claude implements, gemini reviews independently"],
      },
      approval_reasons: ["git commit / merge / push"],
      relevant_files: ["backend/x.py"],
      steps: [
        { order: 1, agent_id: "claude", step_type: "execute", depends_on: [] },
        { order: 2, agent_id: "gemini", step_type: "review", depends_on: [1] },
      ],
    };
    const onClose = vi.fn();
    render(<PlanPreviewPanel preview={preview} onClose={onClose} />);
    expect(screen.getByText("claude implements, gemini reviews independently")).toBeInTheDocument();
    expect(screen.getByText(/Needs your approval before it starts/)).toBeInTheDocument();
    expect(screen.getByText(/backend\/x\.py/)).toBeInTheDocument();
    fireEvent.click(screen.getByText("Close"));
    expect(onClose).toHaveBeenCalled();
  });
});
