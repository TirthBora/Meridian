import "server-only";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

/**
 * Server-only helpers for the backend-for-frontend (BFF).
 *
 * The long-lived Meridian API token is read from the owner-only file
 * `<MERIDIAN_HOME>/auth/api_token` on each request (so rotation needs no
 * restart). It must never reach browser code, client bundles, storage, logs
 * or URLs. The `server-only` import makes any accidental client import a
 * build error.
 */

const LOOPBACK_HOSTS = new Set(["127.0.0.1", "localhost", "[::1]"]);
const DEFAULT_BACKEND = "http://127.0.0.1:8000";

export class BackendConfigError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "BackendConfigError";
  }
}

export function getMeridianHome(): string {
  const home = process.env.MERIDIAN_HOME?.trim();
  return home ? path.resolve(home) : path.join(os.homedir(), ".meridian");
}

/** Reads the bearer token; returns null if missing or malformed. */
export function getServerApiToken(): string | null {
  const tokenPath = path.join(getMeridianHome(), "auth", "api_token");
  try {
    const token = fs.readFileSync(tokenPath, "utf8").trim();
    return token.length >= 40 ? token : null;
  } catch {
    return null;
  }
}

/**
 * The single trusted backend origin (`scheme://host:port`, no path).
 *
 * `MERIDIAN_BACKEND_URL` may only point at a loopback host over http(s) with
 * no credentials, path, query or fragment. Anything else throws, so the bearer
 * token can never be sent to an arbitrary destination by misconfiguration.
 */
export function getBackendOrigin(): string {
  const raw = (process.env.MERIDIAN_BACKEND_URL ?? DEFAULT_BACKEND).trim();
  let url: URL;
  try {
    url = new URL(raw);
  } catch {
    throw new BackendConfigError("MERIDIAN_BACKEND_URL is not a valid URL");
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") {
    throw new BackendConfigError("MERIDIAN_BACKEND_URL must use http or https");
  }
  if (!LOOPBACK_HOSTS.has(url.hostname)) {
    throw new BackendConfigError("MERIDIAN_BACKEND_URL must point at a loopback host");
  }
  if (url.username || url.password) {
    throw new BackendConfigError("MERIDIAN_BACKEND_URL must not contain credentials");
  }
  if ((url.pathname && url.pathname !== "/") || url.search || url.hash) {
    throw new BackendConfigError("MERIDIAN_BACKEND_URL must be an origin without path, query or fragment");
  }
  return url.origin;
}

/** Kept for callers that want the HTTP base; identical to the validated origin. */
export function getBackendBaseUrl(): string {
  return getBackendOrigin();
}

/** WebSocket origin of the same trusted backend (ws:// or wss://). */
export function getBackendWsOrigin(): string {
  const origin = getBackendOrigin();
  return origin.replace(/^http(s?):\/\//, (_m, s: string) => `ws${s}://`);
}
