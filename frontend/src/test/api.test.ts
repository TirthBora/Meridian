import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, getApiBaseUrl, meridianApi, trustedWsOrigin } from "@/lib/api";
import type { CreateReviewRequest, CreateTaskRequest } from "@/lib/types";

describe("meridianApi Client", () => {
  const originalFetch = global.fetch;

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    global.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  it("fetches /health and returns parsed JSON", async () => {
    const mockHealth = {
      status: "ok",
      service: "meridian-backend",
      version: "0.1.0",
      meridian_home: "~/.meridian",
      database: "connected",
    };
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => mockHealth,
    });

    const res = await meridianApi.health();
    expect(res).toEqual(mockHealth);
    expect(global.fetch).toHaveBeenCalledWith(
      "/api/proxy/health",
      expect.objectContaining({
        headers: expect.objectContaining({
          "Content-Type": "application/json",
        }),
      })
    );
  });

  it("lists agents via GET /api/v1/agents", async () => {
    const mockAgents = {
      agents: [
        {
          id: "claude",
          name: "Claude Pro",
          role: "Backend",
          cli_command: "cpro",
          cli_version: "2.1.332",
          available: true,
          health: "ready",
          branch: "agent/claude-backend-orchestration",
          worktree_path: "~/meridian-worktrees/claude",
          capabilities: ["backend"],
        },
      ],
    };
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => mockAgents,
    });

    const res = await meridianApi.listAgents();
    expect(res.agents).toHaveLength(1);
    expect(res.agents[0].id).toBe("claude");
    expect(global.fetch).toHaveBeenCalledWith(
      "/api/proxy/api/v1/agents",
      expect.any(Object)
    );
  });

  it("probes an agent with optional deep probe parameter", async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ id: "claude", health: "ready" }),
    });

    await meridianApi.probeAgent("claude", { deep: true });
    expect(global.fetch).toHaveBeenCalledWith(
      "/api/proxy/api/v1/agents/claude/probe?deep=true",
      expect.objectContaining({ method: "POST" })
    );
  });

  it("creates task and posts JSON payload", async () => {
    const taskPayload: CreateTaskRequest = {
      title: "Test Task",
      prompt: "Execute test suite",
      mode: "cross_review",
      primary_agent: "claude",
      reviewer_agent: "gemini",
      target_agents: ["claude", "gemini"],
      auto_start: true,
      metadata: {},
    };

    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        task: { id: "t1", title: "Test Task", mode: "cross_review" },
        execution: { id: "e1", status: "running", steps: [] },
      }),
    });

    const res = await meridianApi.createTask(taskPayload);
    expect(res.execution.id).toBe("e1");
    expect(global.fetch).toHaveBeenCalledWith(
      "/api/proxy/api/v1/tasks",
      expect.objectContaining({ method: "POST" })
    );
  });

  it("creates review supporting null step_id", async () => {
    const reviewPayload: CreateReviewRequest = {
      execution_id: "exec-123",
      step_id: null, // Critical contract test!
      author_agent: "claude",
      reviewer_agent: "gemini",
      decision: "approved",
      summary: "Verified architecture and isolation",
      findings: [],
    };

    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        id: "rev-1",
        ...reviewPayload,
        created_at: "2026-11-28T16:00:00Z",
      }),
    });

    const res = await meridianApi.createReview(reviewPayload);
    expect(res.step_id).toBeNull();
    expect(global.fetch).toHaveBeenCalledWith(
      "/api/proxy/api/v1/reviews",
      expect.objectContaining({
        body: JSON.stringify(reviewPayload),
      })
    );
  });

  it("never sends a bearer token from the browser and always uses the BFF", async () => {
    global.fetch = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ status: "ok" }) });
    await meridianApi.health();
    await meridianApi.listAgents();
    for (const [url, init] of (global.fetch as ReturnType<typeof vi.fn>).mock.calls) {
      expect(String(url).startsWith("/api/proxy/")).toBe(true);
      const headers = init.headers as Record<string, string>;
      expect(Object.keys(headers).map((h) => h.toLowerCase())).not.toContain("authorization");
      expect(headers["X-Meridian-Client"]).toBe("dashboard");
      expect(init.credentials).toBe("same-origin");
    }
    expect(getApiBaseUrl()).toBe("/api/proxy");
  });

  it("only trusts loopback ws(s) origins for tickets", () => {
    expect(trustedWsOrigin("ws://127.0.0.1:8000")).toBe("ws://127.0.0.1:8000");
    expect(trustedWsOrigin("wss://localhost:9443")).toBe("wss://localhost:9443");
    for (const bad of ["ws://evil.example", "wss://127.0.0.1.evil.example", "http://127.0.0.1:8000",
      "ws://user:pw@127.0.0.1:8000", "ws://127.0.0.1:8000/path", "ws://192.168.0.5:8000", "", null, 42]) {
      expect(trustedWsOrigin(bad)).toBeNull();
    }
  });

  it("throws ApiError with status and isConflict helper on 409", async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 409,
      json: async () => ({ detail: "Cannot pause completed execution" }),
    });

    try {
      await meridianApi.pauseExecution("exec-completed");
      expect.unreachable();
    } catch (err) {
      expect(err).toBeInstanceOf(ApiError);
      const apiErr = err as ApiError;
      expect(apiErr.status).toBe(409);
      expect(apiErr.isConflict()).toBe(true);
      expect(apiErr.message).toBe("Cannot pause completed execution");
    }
  });

  it("acquires WebSocket ticket via POST /api/v1/executions/{id}/ws-ticket", async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ ticket: "single-use-ticket-xyz", ws_origin: "ws://127.0.0.1:8000" }),
    });

    const res = await meridianApi.acquireWsTicket("exec-999");
    expect(res.ticket).toBe("single-use-ticket-xyz");
    expect(global.fetch).toHaveBeenCalledWith(
      "/api/proxy/api/v1/executions/exec-999/ws-ticket",
      expect.objectContaining({ method: "POST" })
    );
  });
});
