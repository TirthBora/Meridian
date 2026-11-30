import "server-only";
import { NextRequest, NextResponse } from "next/server";
import {
  BackendConfigError,
  getBackendOrigin,
  getBackendWsOrigin,
  getServerApiToken,
} from "./token";

/**
 * Same-origin backend-for-frontend proxy: the only path by which browser code
 * reaches the Meridian API. It attaches the server-held bearer token, so it
 * must itself refuse anything a hostile web page could trigger:
 *
 * - Host must be an allowed dashboard host (DNS-rebinding defence).
 * - Origin, when present, must be an allowed dashboard origin; any
 *   Sec-Fetch-Site other than same-origin/none is rejected.
 * - State-changing methods additionally require an allowed Origin AND the
 *   custom `X-Meridian-Client: dashboard` header. A cross-site page cannot send
 *   a custom header without a CORS preflight, which this route never approves.
 * - Only allow-listed API paths and methods; no redirects are followed (the
 *   token would otherwise be replayed to the redirect target).
 * - The backend origin itself is validated (loopback only) before any token
 *   is attached.
 */

export const CLIENT_HEADER = "x-meridian-client";
export const CLIENT_HEADER_VALUE = "dashboard";

const ALLOWED_PATH_PREFIXES = [
  "health",
  "api/v1/agents",
  "api/v1/tasks",
  "api/v1/executions",
  "api/v1/reviews",
  "api/v1/analytics",
  "api/v1/context",
  "api/v1/approvals",
  "api/v1/messages",
  "api/v1/git",
  "api/v1/diagnostics",
  "api/v1/memory",
];
const ALLOWED_METHODS = new Set(["GET", "POST", "PATCH"]);
const STRIPPED_QUERY_KEYS = new Set(["token", "access_token", "ticket"]);
const TICKET_PATH =
  /^(api\/v1\/executions\/[A-Za-z0-9-]{1,64}\/ws-ticket|api\/v1\/agents\/ws-ticket)$/;
const SEGMENT = /^[A-Za-z0-9._~-]+$/;

function dashboardOrigins(): Set<string> {
  const raw = process.env.MERIDIAN_DASHBOARD_ORIGINS ?? "http://localhost:3000,http://127.0.0.1:3000";
  const origins = new Set<string>();
  for (const item of raw.split(",")) {
    const value = item.trim();
    if (!value || value.includes("*")) continue;
    try {
      const url = new URL(value);
      if ((url.protocol === "http:" || url.protocol === "https:") && !url.username && !url.password) {
        origins.add(url.origin);
      }
    } catch {
      // ignore malformed entries
    }
  }
  return origins;
}

function deny(status: number, detail: string): Response {
  return NextResponse.json({ detail }, { status });
}

/** Validates the API path: allow-listed prefix, plain segments only. */
export function isAllowedPath(pathSegments: string[]): boolean {
  if (!pathSegments || pathSegments.length === 0) return false;
  for (const segment of pathSegments) {
    if (!segment || segment === "." || segment === ".." || !SEGMENT.test(segment)) {
      return false;
    }
  }
  const normalized = pathSegments.join("/");
  return ALLOWED_PATH_PREFIXES.some(
    (prefix) => normalized === prefix || normalized.startsWith(`${prefix}/`)
  );
}

/** Rejects cross-site, cross-origin and rebinding requests. Returns an error response or null. */
export function checkBrowserRequest(request: NextRequest): Response | null {
  const allowed = dashboardOrigins();
  const allowedHosts = new Set(Array.from(allowed, (o) => new URL(o).host));
  const host = request.headers.get("host");
  if (!host || !allowedHosts.has(host.toLowerCase())) {
    return deny(403, "Forbidden: unexpected Host");
  }
  const origin = request.headers.get("origin");
  if (origin !== null && !allowed.has(origin)) {
    return deny(403, "Forbidden: cross-origin request");
  }
  const site = request.headers.get("sec-fetch-site");
  if (site !== null && site !== "same-origin" && site !== "none") {
    return deny(403, "Forbidden: cross-site request");
  }
  const method = request.method.toUpperCase();
  if (method !== "GET") {
    if (origin === null) {
      return deny(403, "Forbidden: state-changing requests must carry an Origin");
    }
    if (request.headers.get(CLIENT_HEADER) !== CLIENT_HEADER_VALUE) {
      return deny(403, "Forbidden: missing client header");
    }
  }
  return null;
}

export async function handleProxyRequest(
  request: NextRequest,
  pathSegments: string[]
): Promise<Response> {
  const method = request.method.toUpperCase();
  if (!ALLOWED_METHODS.has(method)) {
    return deny(405, `Method ${method} is not permitted through the proxy.`);
  }
  const rejected = checkBrowserRequest(request);
  if (rejected) return rejected;
  if (!isAllowedPath(pathSegments)) {
    return deny(403, "Forbidden: target path is not in the Meridian API allowlist.");
  }

  let backendOrigin: string;
  try {
    backendOrigin = getBackendOrigin();
  } catch (err) {
    const reason = err instanceof BackendConfigError ? err.message : "invalid backend configuration";
    return deny(500, `Proxy misconfigured: ${reason}`);
  }
  const token = getServerApiToken();
  if (!token) {
    return deny(503, "Meridian backend token is not initialized; start the backend once to create it.");
  }

  const apiPath = pathSegments.join("/");
  const targetUrl = new URL(`/${apiPath}`, backendOrigin);
  new URL(request.url).searchParams.forEach((value, key) => {
    if (!STRIPPED_QUERY_KEYS.has(key.toLowerCase())) targetUrl.searchParams.append(key, value);
  });
  if (targetUrl.origin !== backendOrigin) {
    return deny(403, "Forbidden: resolved target left the backend origin.");
  }

  // The CSRF check above guarantees mutating requests came from the dashboard;
  // the backend records this label as the deciding actor (e.g. approvals).
  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
    [CLIENT_HEADER]: CLIENT_HEADER_VALUE,
  };
  const contentType = request.headers.get("content-type");
  if (contentType) headers["Content-Type"] = contentType;
  const accept = request.headers.get("accept");
  if (accept) headers["Accept"] = accept;
  const lastEventId = request.headers.get("last-event-id");
  if (lastEventId && /^\d{1,12}$/.test(lastEventId)) headers["Last-Event-ID"] = lastEventId;

  let body: string | null = null;
  if (method !== "GET") {
    body = await request.text().catch(() => null);
  }

  let backendRes: Response;
  try {
    backendRes = await fetch(targetUrl, {
      method,
      headers,
      body,
      redirect: "error", // never replay the bearer token to a redirect target
      cache: "no-store",
    });
  } catch {
    return deny(502, "Unable to reach the Meridian backend.");
  }

  const responseType = backendRes.headers.get("content-type") ?? "application/json";
  if (responseType.includes("text/event-stream") && backendRes.body) {
    return new Response(backendRes.body, {
      status: backendRes.status,
      headers: { "Content-Type": "text/event-stream", "Cache-Control": "no-cache, no-transform" },
    });
  }

  let text = await backendRes.text();
  if (method === "POST" && backendRes.ok && TICKET_PATH.test(apiPath)) {
    // Tell the browser the one trusted WebSocket origin, computed server-side
    // from the validated backend origin, so tickets can't be sent elsewhere.
    try {
      const payload = JSON.parse(text) as Record<string, unknown>;
      payload.ws_origin = getBackendWsOrigin();
      text = JSON.stringify(payload);
    } catch {
      return deny(502, "Malformed ticket response from backend.");
    }
  }
  return new Response(text, {
    status: backendRes.status,
    headers: { "Content-Type": responseType, "Cache-Control": "no-store" },
  });
}
