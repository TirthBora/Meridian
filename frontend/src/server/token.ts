import fs from "node:fs";
import path from "node:path";
import os from "node:os";

/**
 * Resolves the Meridian configuration directory (~/.meridian or $MERIDIAN_HOME).
 * Guaranteed to run only server-side.
 */
export function getMeridianHome(): string {
  if (process.env.MERIDIAN_HOME && process.env.MERIDIAN_HOME.trim()) {
    return path.resolve(process.env.MERIDIAN_HOME.trim());
  }
  return path.join(os.homedir(), ".meridian");
}

/**
 * Reads the backend bearer token stored at ~/.meridian/auth/api_token.
 * Never exposed to browser bundles or client-side JavaScript.
 */
export function getServerApiToken(): string | null {
  if (process.env.MERIDIAN_API_TOKEN && process.env.MERIDIAN_API_TOKEN.trim()) {
    return process.env.MERIDIAN_API_TOKEN.trim();
  }

  const tokenPath = path.join(getMeridianHome(), "auth", "api_token");
  try {
    if (!fs.existsSync(tokenPath)) {
      return null;
    }
    const token = fs.readFileSync(tokenPath, "utf8").trim();
    return token.length > 0 ? token : null;
  } catch {
    return null;
  }
}

/**
 * Backend FastAPI service URL (defaults to http://127.0.0.1:8000).
 */
export function getBackendBaseUrl(): string {
  return (process.env.MERIDIAN_BACKEND_URL || "http://127.0.0.1:8000").replace(
    /\/+$/,
    ""
  );
}

/**
 * Backend WebSocket service URL (defaults to ws://127.0.0.1:8000).
 */
export function getBackendWsUrl(): string {
  const httpUrl = getBackendBaseUrl();
  if (httpUrl.startsWith("https://")) {
    return httpUrl.replace("https://", "wss://");
  }
  if (httpUrl.startsWith("http://")) {
    return httpUrl.replace("http://", "ws://");
  }
  return `ws://${httpUrl.replace(/^.*:\/\//, "")}`;
}
