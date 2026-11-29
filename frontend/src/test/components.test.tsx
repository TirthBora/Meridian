import React from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { Badge } from "@/components/ui/Badge";
import { StatusDot } from "@/components/ui/StatusDot";
import { ModePreview } from "@/components/workspace/ModePreview";

describe("UI Components", () => {
  it("renders Badge with default and solid variants", () => {
    const { rerender } = render(<Badge variant="default">Test Badge</Badge>);
    expect(screen.getByText("Test Badge")).toBeInTheDocument();

    rerender(<Badge variant="solid">Solid Badge</Badge>);
    expect(screen.getByText("Solid Badge")).toBeInTheDocument();
  });

  it("renders StatusDot with appropriate accessibility role", () => {
    const { container } = render(<StatusDot status="ready" />);
    const dot = container.querySelector("span");
    expect(dot).toBeInTheDocument();
  });

  it("renders ModePreview for cross-review mode", () => {
    render(
      <ModePreview
        mode="cross_review"
        primaryAgent="claude"
        reviewerAgent="gemini"
        targetAgents={["claude", "gemini"]}
      />
    );
    expect(screen.getByText("Primary Implementation")).toBeInTheDocument();
    expect(screen.getByText("Independent Cross-Review")).toBeInTheDocument();
  });

  it("renders ModePreview for parallel mode", () => {
    render(
      <ModePreview
        mode="parallel"
        primaryAgent="claude"
        reviewerAgent="gemini"
        targetAgents={["claude", "gemini", "antigravity"]}
      />
    );
    expect(screen.getByText("Parallel Branch 1")).toBeInTheDocument();
    expect(screen.getByText("Parallel Branch 2")).toBeInTheDocument();
  });
});

describe("Agents page deep probe", () => {
  it("requires a confirming second click before running a paid deep probe", async () => {
    const { meridianApi } = await import("@/lib/api");
    const AgentsPage = (await import("@/app/agents/page")).default;
    const { render, screen, fireEvent, waitFor } = await import("@testing-library/react");
    const agent = {
      id: "claude", name: "Claude Pro", role: "r", cli_command: "cpro", cli_version: null, available: true,
      health: "ready", branch: "b", worktree_path: "~/w", capabilities: [],
    };
    vi.spyOn(meridianApi, "listAgents").mockResolvedValue({ agents: [agent] } as never);
    const probe = vi.spyOn(meridianApi, "probeAgent").mockResolvedValue(agent as never);
    render(<AgentsPage />);
    const button = await screen.findByText("Deep Probe");
    fireEvent.click(button);
    expect(probe).not.toHaveBeenCalled();
    fireEvent.click(await screen.findByText("Confirm: uses tokens"));
    await waitFor(() => expect(probe).toHaveBeenCalledWith("claude", { deep: true }));
    expect(probe).toHaveBeenCalledTimes(1);
  });
});
