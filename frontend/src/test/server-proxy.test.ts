import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { isAllowedPath, handleProxyRequest } from "@/server/proxy";
import * as tokenModule from "@/server/token";
import { NextRequest } from "next/server";

describe("Server-Side API Proxy & Security Boundaries", () => {
  describe("isAllowedPath (SSRF & Path Traversal Prevention)", () => {
    it("allows registered Meridian API prefixes", () => {
      expect(isAllowedPath(["health"])).toBe(true);
      expect(isAllowedPath(["api", "v1", "agents"])).toBe(true);
      expect(isAllowedPath(["api", "v1", "agents", "claude", "probe"])).toBe(true);
      expect(isAllowedPath(["api", "v1", "tasks"])).toBe(true);
      expect(isAllowedPath(["api", "v1", "executions"])).toBe(true);
      expect(
        isAllowedPath(["api", "v1", "executions", "exec-123", "ws-ticket"])
      ).toBe(true);
      expect(
        isAllowedPath(["api", "v1", "executions", "exec-123", "stream"])
      ).toBe(true);
      expect(isAllowedPath(["api", "v1", "reviews"])).toBe(true);
      expect(isAllowedPath(["api", "v1", "analytics", "summary"])).toBe(true);
      expect(isAllowedPath(["api", "v1", "context"])).toBe(true);
    });

    it("rejects traversal and non-allowlisted destinations", () => {
      expect(isAllowedPath([])).toBe(false);
      expect(isAllowedPath(["..", "etc", "passwd"])).toBe(false);
      expect(isAllowedPath(["api", "v1", "..", "..", "secrets"])).toBe(false);
      expect(isAllowedPath(["admin", "dump"])).toBe(false);
      expect(isAllowedPath(["metadata", "instance"])).toBe(false);
      expect(isAllowedPath(["api", "v2", "unknown"])).toBe(false);
    });

    it("rejects path segments containing slashes, backslashes, colons, or url-encoded traversal", () => {
      expect(isAllowedPath(["api/v1/agents"])).toBe(false);
      expect(isAllowedPath(["api\\v1\\agents"])).toBe(false);
      expect(isAllowedPath(["http:", "evil.com"])).toBe(false);
      expect(isAllowedPath(["%2e%2e"])).toBe(false);
    });
  });

  describe("handleProxyRequest Authentication & Method Guards", () => {
    const originalFetch = global.fetch;

    beforeEach(() => {
      vi.restoreAllMocks();
    });

    afterEach(() => {
      global.fetch = originalFetch;
    });

    it("rejects unpermitted HTTP methods with 405", async () => {
      const req = new NextRequest("http://localhost:3000/api/proxy/health", {
        method: "PUT",
      });
      const res = await handleProxyRequest(req, ["health"]);
      expect(res.status).toBe(405);
      const json = await res.json();
      expect(json.detail).toContain("Method PUT is not permitted");
    });

    it("rejects non-allowlisted paths with 403 Forbidden", async () => {
      const req = new NextRequest("http://localhost:3000/api/proxy/admin", {
        method: "GET",
      });
      const res = await handleProxyRequest(req, ["admin"]);
      expect(res.status).toBe(403);
      const json = await res.json();
      expect(json.detail).toContain("Forbidden");
    });

    it("returns 503 when backend authentication token is not initialized", async () => {
      vi.spyOn(tokenModule, "getServerApiToken").mockReturnValue(null);

      const req = new NextRequest("http://localhost:3000/api/proxy/health", {
        method: "GET",
      });
      const res = await handleProxyRequest(req, ["health"]);
      expect(res.status).toBe(503);
      const json = await res.json();
      expect(json.detail).toContain("backend authentication token is not initialized");
    });

    it("attaches server-side Bearer token and forwards valid requests", async () => {
      vi.spyOn(tokenModule, "getServerApiToken").mockReturnValue("test-secret-token");
      vi.spyOn(tokenModule, "getBackendBaseUrl").mockReturnValue("http://127.0.0.1:8000");

      global.fetch = vi.fn().mockResolvedValue({
        status: 200,
        headers: new Headers({ "content-type": "application/json" }),
        text: async () => JSON.stringify({ status: "ok" }),
      });

      const req = new NextRequest("http://localhost:3000/api/proxy/health", {
        method: "GET",
      });
      const res = await handleProxyRequest(req, ["health"]);
      expect(res.status).toBe(200);

      expect(global.fetch).toHaveBeenCalledWith(
        "http://127.0.0.1:8000/health",
        expect.objectContaining({
          method: "GET",
          headers: expect.objectContaining({
            Authorization: "Bearer test-secret-token",
          }),
        })
      );
    });

    it("returns 502 with friendly error when backend is unreachable", async () => {
      vi.spyOn(tokenModule, "getServerApiToken").mockReturnValue("test-token");
      global.fetch = vi.fn().mockRejectedValue(new Error("ECONNREFUSED"));

      const req = new NextRequest("http://localhost:3000/api/proxy/health", {
        method: "GET",
      });
      const res = await handleProxyRequest(req, ["health"]);
      expect(res.status).toBe(502);
      const json = await res.json();
      expect(json.detail).toContain("Unable to reach Meridian backend service");
    });
  });

  describe("Server Token Isolation", () => {
    beforeEach(() => {
      vi.restoreAllMocks();
    });

    afterEach(() => {
      vi.restoreAllMocks();
    });

    it("reads custom MERIDIAN_HOME when provided", () => {
      const originalHome = process.env.MERIDIAN_HOME;
      try {
        process.env.MERIDIAN_HOME = "/custom/meridian/home";
        const home = tokenModule.getMeridianHome();
        expect(home).toContain("custom");
      } finally {
        if (originalHome) {
          process.env.MERIDIAN_HOME = originalHome;
        } else {
          delete process.env.MERIDIAN_HOME;
        }
      }
    });

    it("prefers explicit MERIDIAN_API_TOKEN environment variable when set", () => {
      const originalToken = process.env.MERIDIAN_API_TOKEN;
      try {
        process.env.MERIDIAN_API_TOKEN = "explicit-env-token";
        expect(tokenModule.getServerApiToken()).toBe("explicit-env-token");
      } finally {
        if (originalToken) {
          process.env.MERIDIAN_API_TOKEN = originalToken;
        } else {
          delete process.env.MERIDIAN_API_TOKEN;
        }
      }
    });
  });
});
