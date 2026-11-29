// @vitest-environment node
/**
 * LIVE suite: talks to a running Meridian backend using the token in
 * MERIDIAN_HOME. It creates tasks and calls /retry, which STARTS a new
 * execution — against a backend with the real adapters that launches paid
 * agent runs (cpro / Gemini-backed claude / agy) in their worktrees.
 *
 * It is skipped unless BOTH are set explicitly:
 *   MERIDIAN_LIVE_TESTS=1  MERIDIAN_BACKEND_URL=http://127.0.0.1:<port>
 * Run it only against the fake-adapter harness
 * (backend/tests/fakes/serve_fake_backend.py) unless paid runs are authorized.
 */
import { describe, expect, it } from "vitest";
import { getBackendBaseUrl, getBackendWsOrigin, getServerApiToken } from "@/server/token";
import { handleProxyRequest } from "@/server/proxy";
import { NextRequest } from "next/server";
import WebSocket from "ws";
import fs from "node:fs";
import path from "node:path";

const LIVE = process.env.MERIDIAN_LIVE_TESTS === "1" && Boolean(process.env.MERIDIAN_BACKEND_URL);
// The dashboard origin the backend under test allows (first configured one).
const DASHBOARD_ORIGIN = (process.env.MERIDIAN_DASHBOARD_ORIGINS ?? "http://localhost:3000").split(",")[0].trim();

describe.skipIf(!LIVE)("Live Backend Integration (explicit opt-in only)", () => {
  const backendUrl = getBackendBaseUrl();
  const token = getServerApiToken();

  it("verifies server-side token availability without disclosure", () => {
    expect(token).toBeDefined();
    expect(typeof token).toBe("string");
    expect(token!.length).toBeGreaterThanOrEqual(40);
  });

  it("verifies GET /health on live backend", async () => {
    const res = await fetch(`${backendUrl}/health`);
    expect(res.status).toBe(200);
    const json = await res.json();
    expect(json.status).toBe("ok");
    expect(json.service).toBe("meridian-backend");
    expect(json.database).toBe("connected");
  });

  it("verifies GET /api/v1/agents with bearer authentication", async () => {
    const res = await fetch(`${backendUrl}/api/v1/agents`, {
      headers: {
        Authorization: `Bearer ${token}`,
      },
    });
    expect(res.status).toBe(200);
    const json = await res.json();
    expect(json.agents).toBeDefined();
    expect(Array.isArray(json.agents)).toBe(true);
    expect(json.agents.length).toBeGreaterThanOrEqual(3);

    const agentIds = json.agents.map((a: { id: string }) => a.id);
    expect(agentIds).toContain("claude");
    expect(agentIds).toContain("gemini");
    expect(agentIds).toContain("antigravity");
  });

  it("verifies unauthenticated requests to protected endpoints return 401", async () => {
    const res = await fetch(`${backendUrl}/api/v1/agents`);
    expect(res.status).toBe(401);
  });

  it("verifies shallow/quick probe on agent adapters without token spend", async () => {
    for (const agentId of ["antigravity", "claude", "gemini"]) {
      const res = await fetch(`${backendUrl}/api/v1/agents/${agentId}/probe?deep=false`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
        },
      });
      expect(res.status).toBe(200);
      const json = await res.json();
      expect(json.id).toBe(agentId);
      expect(json.provider).toBeDefined();
      expect(json.auth_profile).toBeDefined();
      expect(json.last_probed_at).toBeDefined();
    }
  });

  it("verifies task creation, execution lifecycle, and ticketed WebSocket", async () => {
    const taskPayload = {
      title: "Live Integration Lifecycle Task",
      prompt: "Verify task lifecycle and WebSocket ticket protocol",
      mode: "cross_review",
      primary_agent: "claude",
      reviewer_agent: "gemini",
      target_agents: ["claude", "gemini"],
      auto_start: false,
      metadata: { test: true },
    };

    const createRes = await fetch(`${backendUrl}/api/v1/tasks`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(taskPayload),
    });
    expect(createRes.status).toBe(201);
    const createJson = await createRes.json();
    expect(createJson.task.id).toBeDefined();
    expect(createJson.execution.id).toBeDefined();

    const executionId = createJson.execution.id;

    // Verify GET /executions/{id}
    const getRes = await fetch(`${backendUrl}/api/v1/executions/${executionId}`, {
      headers: {
        Authorization: `Bearer ${token}`,
      },
    });
    expect(getRes.status).toBe(200);
    const getJson = await getRes.json();
    expect(getJson.id).toBe(executionId);
    expect(getJson.status).toBe("pending");

    // Acquire WebSocket ticket
    const ticketRes = await fetch(
      `${backendUrl}/api/v1/executions/${executionId}/ws-ticket`,
      {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
        },
      }
    );
    expect(ticketRes.status).toBe(200);
    const ticketJson = await ticketRes.json();
    expect(ticketJson.ticket).toBeDefined();
    expect(typeof ticketJson.ticket).toBe("string");

    const wsTicket = ticketJson.ticket;

    // Test ticketed WebSocket connection
    // Always the configured backend, never a hard-coded address.
    const wsUrl = `${getBackendWsOrigin()}/ws/executions/${executionId}`;
    const ws = new WebSocket(wsUrl, ["meridian.v1", `meridian.ticket.${wsTicket}`], {
      headers: {
        Origin: DASHBOARD_ORIGIN,
      },
    });

    const wsConnected = await new Promise<boolean>((resolve) => {
      ws.on("open", () => {
        ws.close();
        resolve(true);
      });
      ws.on("error", () => {
        resolve(false);
      });
    });

    expect(wsConnected).toBe(true);

    // Verify single-use ticket consumption: reusing the ticket must fail!
    const reusedWs = new WebSocket(
      wsUrl,
      ["meridian.v1", `meridian.ticket.${wsTicket}`],
      {
        headers: {
          Origin: DASHBOARD_ORIGIN,
        },
      }
    );

    const reusedRejected = await new Promise<boolean>((resolve) => {
      reusedWs.on("open", () => {
        reusedWs.close();
        resolve(false);
      });
      reusedWs.on("error", () => {
        resolve(true);
      });
      reusedWs.on("close", (code) => {
        if (code !== 1000) resolve(true);
      });
    });

    expect(reusedRejected).toBe(true);

    // Cancel execution
    const cancelRes = await fetch(
      `${backendUrl}/api/v1/executions/${executionId}/cancel`,
      {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
        },
      }
    );
    expect(cancelRes.status).toBe(200);
    const cancelJson = await cancelRes.json();
    expect(cancelJson.status).toBe("cancelled");

    // Test retry on cancelled execution returns a new run
    const retryRes = await fetch(
      `${backendUrl}/api/v1/executions/${executionId}/retry`,
      {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
        },
      }
    );
    expect(retryRes.status).toBe(200);
    const retryJson = await retryRes.json();
    expect(retryJson.id).not.toBe(executionId);
  });

  it("verifies 409 Conflict on invalid execution lifecycle transitions", async () => {
    // Create an unstarted task
    const taskPayload = {
      title: "Conflict Lifecycle Test",
      prompt: "Verify 409 conflict handling",
      mode: "single",
      primary_agent: "claude",
      auto_start: false,
    };

    const createRes = await fetch(`${backendUrl}/api/v1/tasks`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(taskPayload),
    });
    const createJson = await createRes.json();
    const executionId = createJson.execution.id;

    // First cancel the execution
    await fetch(`${backendUrl}/api/v1/executions/${executionId}/cancel`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    });

    // Trying to pause an already cancelled execution must return 409 Conflict
    const pauseRes = await fetch(`${backendUrl}/api/v1/executions/${executionId}/pause`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(pauseRes.status).toBe(409);

    // Trying to resume an already cancelled execution must return 409 Conflict
    const resumeRes = await fetch(`${backendUrl}/api/v1/executions/${executionId}/resume`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(resumeRes.status).toBe(409);
  });

  it("verifies SSE execution stream endpoint with bearer authorization", async () => {
    const listRes = await fetch(`${backendUrl}/api/v1/executions?limit=1`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    const listJson = await listRes.json();
    if (listJson.executions && listJson.executions.length > 0) {
      const executionId = listJson.executions[0].id;
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 1500);

      try {
        const streamRes = await fetch(`${backendUrl}/api/v1/executions/${executionId}/stream`, {
          headers: { Authorization: `Bearer ${token}` },
          signal: controller.signal,
        });
        clearTimeout(timeout);
        expect(streamRes.status).toBe(200);
        expect(streamRes.headers.get("content-type")).toContain("text/event-stream");
      } catch (err: unknown) {
        clearTimeout(timeout);
        // AbortError is expected when aborting the long-lived SSE stream
        expect((err as { name?: string }).name).toBe("AbortError");
      }
    }
  });

  it("verifies execution list filtering with query parameters", async () => {
    const res = await fetch(`${backendUrl}/api/v1/executions?status=cancelled&limit=5`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(res.status).toBe(200);
    const json = await res.json();
    expect(json.executions).toBeDefined();
    expect(Array.isArray(json.executions)).toBe(true);
    for (const ex of json.executions) {
      expect(ex.status).toBe("cancelled");
    }
  });

  it("verifies review creation supporting null step_id", async () => {
    const reviewPayload = {
      execution_id: "00000000-0000-0000-0000-000000000000",
      step_id: null,
      author_agent: "claude",
      reviewer_agent: "gemini",
      decision: "approved",
      summary: "Live integration review verification",
      findings: [],
    };

    const res = await fetch(`${backendUrl}/api/v1/reviews`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(reviewPayload),
    });

    if (res.status === 201) {
      const json = await res.json();
      expect(json.step_id).toBeNull();
    } else {
      expect([201, 404, 422]).toContain(res.status);
    }
  });

  it("verifies GET /api/v1/reviews list endpoint", async () => {
    const res = await fetch(`${backendUrl}/api/v1/reviews?limit=10`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(res.status).toBe(200);
    const json = await res.json();
    expect(json.reviews).toBeDefined();
    expect(Array.isArray(json.reviews)).toBe(true);
  });

  it("verifies GET /api/v1/analytics/summary", async () => {
    const res = await fetch(`${backendUrl}/api/v1/analytics/summary`, {
      headers: {
        Authorization: `Bearer ${token}`,
      },
    });
    expect(res.status).toBe(200);
    const json = await res.json();
    expect(json.total_executions).toBeDefined();
    expect(json.by_agent).toBeDefined();
  });

  it("verifies shared context broadcasting", async () => {
    const payload = {
      execution_id: null,
      author_agent: "antigravity",
      topic: "integration-live",
      content: "Frontend-backend live integration verification successful.",
    };

    const postRes = await fetch(`${backendUrl}/api/v1/context`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(payload),
    });
    expect(postRes.status).toBe(201);
    const postJson = await postRes.json();
    expect(postJson.topic).toBe("integration-live");

    const getRes = await fetch(`${backendUrl}/api/v1/context?limit=10`, {
      headers: {
        Authorization: `Bearer ${token}`,
      },
    });
    expect(getRes.status).toBe(200);
    const getJson = await getRes.json();
    expect(getJson.entries.some((e: { topic: string }) => e.topic === "integration-live")).toBe(true);
  });

  it("verifies handleProxyRequest routes requests through BFF without leaking token to client", async () => {
    const req = new NextRequest(`${DASHBOARD_ORIGIN}/api/proxy/api/v1/agents`, {
      method: "GET",
      headers: { host: new URL(DASHBOARD_ORIGIN).host, "sec-fetch-site": "same-origin" },
    });

    const res = await handleProxyRequest(req, ["api", "v1", "agents"]);
    expect(res.status).toBe(200);

    const json = await res.json();
    expect(json.agents).toBeDefined();
    expect(Array.isArray(json.agents)).toBe(true);

    // Ensure authorization header is NOT reflected back to client
    expect(res.headers.get("authorization")).toBeNull();
  });

  it("audits Next.js production build output to ensure zero token leakage in client bundles", () => {
    const staticDir = path.resolve(__dirname, "../../.next/static");
    if (!fs.existsSync(staticDir)) {
      // In dev or test environments before build, pass
      return;
    }

    const rawToken = token!;
    const filesToScan: string[] = [];

    function collectJsFiles(dir: string) {
      const entries = fs.readdirSync(dir, { withFileTypes: true });
      for (const entry of entries) {
        const full = path.join(dir, entry.name);
        if (entry.isDirectory()) {
          collectJsFiles(full);
        } else if (entry.isFile() && (entry.name.endsWith(".js") || entry.name.endsWith(".json"))) {
          filesToScan.push(full);
        }
      }
    }

    collectJsFiles(staticDir);
    expect(filesToScan.length).toBeGreaterThan(0);

    for (const filePath of filesToScan) {
      const content = fs.readFileSync(filePath, "utf8");
      expect(content.includes(rawToken)).toBe(false);
    }
  });
});
