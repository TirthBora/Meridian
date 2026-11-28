import React from "react";
import { Card, CardHeader, CardTitle } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import type { AgentId, ExecutionMode } from "@/lib/types";

export interface ModePreviewProps {
  mode: ExecutionMode;
  primaryAgent: AgentId;
  reviewerAgent: AgentId;
  targetAgents: AgentId[];
}

interface PreviewStep {
  index: number;
  label: string;
  agent: string;
  detail: string;
}

export function buildModeSteps({
  mode,
  primaryAgent,
  reviewerAgent,
  targetAgents,
}: ModePreviewProps): PreviewStep[] {
  const targets = targetAgents.length > 0 ? targetAgents : [primaryAgent];

  switch (mode) {
    case "single":
      return [
        {
          index: 1,
          label: "Execute Task",
          agent: primaryAgent,
          detail: "Single-agent isolated execution",
        },
      ];
    case "parallel":
      return targets.map((agent, i) => ({
        index: i + 1,
        label: `Parallel Branch ${i + 1}`,
        agent,
        detail: "Concurrent independent execution",
      }));
    case "pipeline":
      return targets.map((agent, i) => ({
        index: i + 1,
        label: `Stage ${i + 1}`,
        agent,
        detail:
          i === 0
            ? "Initial implementation stage"
            : `Receives output from Stage ${i}`,
      }));
    case "cross_review":
      return [
        {
          index: 1,
          label: "Primary Implementation",
          agent: primaryAgent,
          detail: "Produces artifact / code changes",
        },
        {
          index: 2,
          label: "Independent Cross-Review",
          agent: reviewerAgent,
          detail: "Verifies invariants & findings (author != reviewer)",
        },
      ];
    case "consensus":
      return [
        ...targets.map((agent, i) => ({
          index: i + 1,
          label: `Proposal ${i + 1}`,
          agent,
          detail: "Generates independent solution proposal",
        })),
        {
          index: targets.length + 1,
          label: "Consensus Synthesis",
          agent: primaryAgent,
          detail: "Aggregates and reconciles agent proposals",
        },
      ];
  }
}

export function ModePreview(props: ModePreviewProps) {
  const steps = buildModeSteps(props);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Execution Plan Preview</CardTitle>
        <Badge variant="outline">{props.mode}</Badge>
      </CardHeader>

      <div className="space-y-2.5">
        {steps.map((step) => (
          <div
            key={`${step.index}-${step.agent}`}
            className="flex items-start gap-3 rounded-md border border-border bg-background px-3 py-2.5"
          >
            <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded border border-border-strong font-mono text-[11px] text-zinc-200">
              {step.index}
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium text-foreground">
                  {step.label}
                </span>
                <Badge variant="muted">{step.agent}</Badge>
              </div>
              <p className="mt-0.5 font-mono text-[11px] text-subtle">
                {step.detail}
              </p>
            </div>
          </div>
        ))}
      </div>
    </Card>
  );
}
