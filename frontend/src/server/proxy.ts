import { NextRequest, NextResponse } from "next/server";
import { getBackendBaseUrl, getServerApiToken } from "./token";

const ALLOWED_PATH_PREFIXES = [
  "health",
  "api/v1/agents",
  "api/v1/tasks",
  "api/v1/executions",
  "api/v1/reviews",
  "api/v1/analytics",
  "api/v1/context",
];

const ALLOWED_METHODS = new Set(["GET", "POST", "PATCH", "DELETE"]);

/**
 * Validates whether the requested path is safe and in the allowlist.
 * Blocks path traversal and arbitrary SSRF destinations.
 */
export function isAllowedPath(pathSegments: string[]): boolean {
  if (!pathSegments || pathSegments.length === 0) return false;

  for (const segment of pathSegments) {
    if (
      !segment ||
      segment === ".." ||
      segment === "." ||
      segment.includes("/") ||
      segment.includes("\\") ||
      segment.includes(":") ||
      segment.includes("//") ||
      segment.includes("%2e") ||
      segment.includes("%2f") ||
      segment.includes("%5c")
    ) {
      return false;
    }
  }

  const normalized = pathSegments.join("/");
  return ALLOWED_PATH_PREFIXES.some(
    (prefix) => normalized === prefix || normalized.startsWith(`${prefix}/`)
  );
}

/**
 * Handles server-side API proxy requests to the Meridian FastAPI backend.
 */
export async function handleProxyRequest(
  request: NextRequest,
  pathSegments: string[]
): Promise<Response> {
  const method = request.method.toUpperCase();
  if (!ALLOWED_METHODS.has(method)) {
    return NextResponse.json(
      { detail: `Method ${method} is not permitted through the proxy.` },
      { status: 405 }
    );
  }

  if (!isAllowedPath(pathSegments)) {
    return NextResponse.json(
      { detail: "Forbidden: target path is not in the Meridian API allowlist." },
      { status: 403 }
    );
  }

  const token = getServerApiToken();
  if (!token) {
    return NextResponse.json(
      {
        detail:
          "Meridian backend authentication token is not initialized. Ensure ~/.meridian/auth/api_token exists.",
      },
      { status: 503 }
    );
  }

  const targetPath = "/" + pathSegments.join("/");
  const targetUrl = new URL(targetPath, getBackendBaseUrl());

  // Forward query parameters
  const requestUrl = new URL(request.url);
  requestUrl.searchParams.forEach((val, key) => {
    targetUrl.searchParams.set(key, val);
  });

  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
  };

  const contentType = request.headers.get("content-type");
  if (contentType) {
    headers["Content-Type"] = contentType;
  }
  const accept = request.headers.get("accept");
  if (accept) {
    headers["Accept"] = accept;
  }

  let body: BodyInit | null = null;
  if (method !== "GET" && method !== "HEAD") {
    try {
      body = await request.text();
    } catch {
      body = null;
    }
  }

  try {
    const backendRes = await fetch(targetUrl.toString(), {
      method,
      headers,
      body,
    });

    // Handle SSE streams
    const isStream =
      targetPath.endsWith("/stream") ||
      backendRes.headers.get("content-type")?.includes("text/event-stream");

    if (isStream && backendRes.body) {
      return new Response(backendRes.body, {
        status: backendRes.status,
        headers: {
          "Content-Type": "text/event-stream",
          "Cache-Control": "no-cache, no-transform",
          Connection: "keep-alive",
        },
      });
    }

    const responseData = await backendRes.text();
    return new Response(responseData, {
      status: backendRes.status,
      headers: {
        "Content-Type":
          backendRes.headers.get("content-type") || "application/json",
      },
    });
  } catch (err) {
    return NextResponse.json(
      {
        detail: `Unable to reach Meridian backend service: ${
          err instanceof Error ? err.message : "Network error"
        }`,
      },
      { status: 502 }
    );
  }
}
