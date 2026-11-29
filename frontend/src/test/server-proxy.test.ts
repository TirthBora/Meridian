// @vitest-environment node
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { NextRequest } from "next/server";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { checkBrowserRequest, handleProxyRequest, isAllowedPath } from "@/server/proxy";
import { getBackendOrigin, getBackendWsOrigin, getServerApiToken } from "@/server/token";

const TOKEN = "t".repeat(43);
const ORIGIN = "http://localhost:3000";
let home: string;

function req(
  urlPath: string,
  init: { method?: string; headers?: Record<string, string>; body?: string } = {}
): NextRequest {
  const method = init.method ?? "GET";
  const headers: Record<string, string> = { host: "localhost:3000", ...(init.headers ?? {}) };
  if (method !== "GET" && !("origin" in headers)) headers.origin = ORIGIN;
  if (method !== "GET" && !("x-meridian-client" in headers)) headers["x-meridian-client"] = "dashboard";
  return new NextRequest(`${ORIGIN}/api/proxy/${urlPath}`, { method, headers, body: init.body });
}

function okFetch(body: unknown = { status: "ok" }, contentType = "application/json") {
  return vi.fn().mockResolvedValue(
    new Response(typeof body === "string" ? body : JSON.stringify(body), {
      status: 200,
      headers: { "content-type": contentType },
    })
  );
}

beforeAll(() => {
  home = fs.mkdtempSync(path.join(os.tmpdir(), "meridian-bff-"));
  fs.mkdirSync(path.join(home, "auth"));
  fs.writeFileSync(path.join(home, "auth", "api_token"), TOKEN);
});
afterAll(() => fs.rmSync(home, { recursive: true, force: true }));

const originalFetch = global.fetch;
beforeEach(() => {
  process.env.MERIDIAN_HOME = home;
  delete process.env.MERIDIAN_BACKEND_URL;
  delete process.env.MERIDIAN_DASHBOARD_ORIGINS;
});
afterEach(() => {
  global.fetch = originalFetch;
  vi.restoreAllMocks();
});

describe("token and backend origin (server-only)", () => {
  it("reads the token from MERIDIAN_HOME and ignores env-var tokens", () => {
    process.env.MERIDIAN_API_TOKEN = "env-token-should-be-ignored-xxxxxxxxxxxxxxxxxx";
    try {
      expect(getServerApiToken()).toBe(TOKEN);
    } finally {
      delete process.env.MERIDIAN_API_TOKEN;
    }
  });

  it("treats a missing or malformed token file as absent", () => {
    process.env.MERIDIAN_HOME = path.join(home, "nope");
    expect(getServerApiToken()).toBeNull();
  });

  it.each(["http://127.0.0.1:8000", "http://localhost:8765", "https://[::1]:9000", "http://127.0.0.1:8000/"])(
    "accepts loopback backend %s",
    (url) => {
      process.env.MERIDIAN_BACKEND_URL = url;
      expect(getBackendOrigin()).toBe(new URL(url).origin);
    }
  );

  it.each([
    "http://evil.example",
    "http://127.0.0.1.evil.example:8000",
    "http://192.168.1.10:8000",
    "ftp://127.0.0.1:8000",
    "http://user:pw@127.0.0.1:8000",
    "http://127.0.0.1:8000/prefix",
    "http://127.0.0.1:8000/?x=1",
    "not a url",
  ])("rejects untrusted backend %s", (url) => {
    process.env.MERIDIAN_BACKEND_URL = url;
    expect(() => getBackendOrigin()).toThrow();
  });

  it("derives the WebSocket origin from the validated backend", () => {
    process.env.MERIDIAN_BACKEND_URL = "https://localhost:9443";
    expect(getBackendWsOrigin()).toBe("wss://localhost:9443");
  });
});

describe("path allow-list", () => {
  it("allows API prefixes and rejects everything else", () => {
    expect(isAllowedPath(["api", "v1", "executions", "e-1", "ws-ticket"])).toBe(true);
    expect(isAllowedPath(["health"])).toBe(true);
    for (const bad of [[], [".."], ["api", "v1", "..", "x"], ["admin"], ["api", "v2"], ["api/v1/agents"],
      ["http:", "evil"], ["%2e%2e"], ["api", "v1", "tasks", "a b"]]) {
      expect(isAllowedPath(bad)).toBe(false);
    }
  });
});

describe("browser request guards (CSRF, cross-origin, DNS rebinding)", () => {
  it("rejects an unexpected Host header", () => {
    const res = checkBrowserRequest(req("health", { headers: { host: "attacker.example:3000" } }));
    expect(res?.status).toBe(403);
  });

  it.each(["http://evil.example", "null", "http://localhost:3000.evil.example"])("rejects Origin %s", (origin) => {
    expect(checkBrowserRequest(req("api/v1/tasks", { headers: { origin } }))?.status).toBe(403);
  });

  it("rejects cross-site fetch metadata even without Origin", () => {
    expect(checkBrowserRequest(req("api/v1/tasks", { headers: { "sec-fetch-site": "cross-site" } }))?.status).toBe(403);
  });

  it("requires Origin and the client header for state-changing methods", () => {
    expect(checkBrowserRequest(req("api/v1/tasks", { method: "POST", headers: { origin: "" } }))?.status).toBe(403);
    const noOrigin = new NextRequest(`${ORIGIN}/api/proxy/api/v1/tasks`, {
      method: "POST", headers: { host: "localhost:3000", "x-meridian-client": "dashboard" },
    });
    expect(checkBrowserRequest(noOrigin)?.status).toBe(403);
    expect(checkBrowserRequest(req("api/v1/tasks", { method: "POST", headers: { "x-meridian-client": "x" } }))?.status).toBe(403);
    expect(checkBrowserRequest(req("api/v1/tasks", { method: "POST" }))).toBeNull();
  });

  it("allows same-origin GETs such as EventSource", () => {
    expect(checkBrowserRequest(req("api/v1/executions/e/stream", { headers: { "sec-fetch-site": "same-origin" } }))).toBeNull();
  });

  it("never contacts the backend for a forged cross-site POST", async () => {
    global.fetch = okFetch();
    const res = await handleProxyRequest(
      req("api/v1/tasks", { method: "POST", headers: { origin: "http://evil.example" }, body: "{}" }),
      ["api", "v1", "tasks"]
    );
    expect(res.status).toBe(403);
    expect(global.fetch).not.toHaveBeenCalled();
  });
});

describe("proxying", () => {
  it("rejects methods outside GET/POST/PATCH", async () => {
    for (const method of ["PUT", "DELETE"]) {
      expect((await handleProxyRequest(req("health", { method }), ["health"])).status).toBe(405);
    }
  });

  it("forwards with the bearer token, no redirects and no caching", async () => {
    global.fetch = okFetch();
    const res = await handleProxyRequest(req("api/v1/agents"), ["api", "v1", "agents"]);
    expect(res.status).toBe(200);
    const [url, init] = (global.fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(String(url)).toBe("http://127.0.0.1:8000/api/v1/agents");
    expect(init.headers.Authorization).toBe(`Bearer ${TOKEN}`);
    expect(init.redirect).toBe("error");
  });

  it("refuses to send the token when the backend URL is untrusted", async () => {
    process.env.MERIDIAN_BACKEND_URL = "http://evil.example";
    global.fetch = okFetch();
    const res = await handleProxyRequest(req("api/v1/agents"), ["api", "v1", "agents"]);
    expect(res.status).toBe(500);
    expect(global.fetch).not.toHaveBeenCalled();
  });

  it("strips token-like query parameters", async () => {
    global.fetch = okFetch();
    const r = new NextRequest(`${ORIGIN}/api/proxy/api/v1/executions?status=running&token=x&access_token=y&ticket=z`, {
      headers: { host: "localhost:3000" },
    });
    await handleProxyRequest(r, ["api", "v1", "executions"]);
    const url = new URL(String((global.fetch as ReturnType<typeof vi.fn>).mock.calls[0][0]));
    expect(Array.from(url.searchParams.keys())).toEqual(["status"]);
  });

  it("returns 503 without contacting the backend when the token is missing", async () => {
    process.env.MERIDIAN_HOME = path.join(home, "missing");
    global.fetch = okFetch();
    expect((await handleProxyRequest(req("health"), ["health"])).status).toBe(503);
    expect(global.fetch).not.toHaveBeenCalled();
  });

  it("maps redirects and network failures to 502 without leaking details", async () => {
    global.fetch = vi.fn().mockRejectedValue(new TypeError("fetch failed: redirect mode is error"));
    const res = await handleProxyRequest(req("health"), ["health"]);
    expect(res.status).toBe(502);
    expect(await res.text()).not.toContain("127.0.0.1");
  });

  it("adds the validated ws_origin to ticket responses", async () => {
    process.env.MERIDIAN_BACKEND_URL = "http://127.0.0.1:8765";
    global.fetch = okFetch({ ticket: "abc", expires_in: 60, subprotocols: [], url: "/ws/executions/e-1" });
    const res = await handleProxyRequest(req("api/v1/executions/e-1/ws-ticket", { method: "POST" }),
      ["api", "v1", "executions", "e-1", "ws-ticket"]);
    expect((await res.json()).ws_origin).toBe("ws://127.0.0.1:8765");
  });

  it("passes SSE through and never echoes the token", async () => {
    global.fetch = okFetch("event: log\ndata: {}\n\n", "text/event-stream");
    const res = await handleProxyRequest(req("api/v1/executions/e/stream"), ["api", "v1", "executions", "e", "stream"]);
    expect(res.headers.get("content-type")).toBe("text/event-stream");
    expect(await res.text()).not.toContain(TOKEN);
  });
});
