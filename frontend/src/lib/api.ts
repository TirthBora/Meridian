import type {
  AgentId,
  AgentSummary,
  AnalyticsSummary,
  CreateContextEntryRequest,
  CreateReviewRequest,
  CreateTaskRequest,
  CreateTaskResponse,
  ExecutionDetail,
  ExecutionLogEntry,
  ExecutionMode,
  ExecutionStatus,
  ExecutionSummary,
  HealthResponse,
  ReviewDecision,
  ReviewRecord,
  SharedContextEntry,
  TaskSummary,
  UpdateReviewRequest,
  WsTicketResponse,
} from "./types";

/**
 * Browser API client. Every call goes to the same-origin BFF (`/api/proxy`),
 * which holds the bearer token server-side. There is deliberately no way to
 * point the browser at the backend directly (no public build-time URL
 * overrides) and no way to give the browser a token.
 */
export const API_BASE = "/api/proxy";
export const CLIENT_HEADER = "X-Meridian-Client";
export const CLIENT_HEADER_VALUE = "dashboard";

const LOOPBACK_HOSTS = new Set(["127.0.0.1", "localhost", "[::1]"]);

export function getApiBaseUrl(): string {
  return API_BASE;
}

/**
 * Validates the WebSocket origin supplied by the BFF before a ticket is sent to
 * it: ws(s) scheme, loopback host, no credentials or path. Returns null if unsafe.
 */
export function trustedWsOrigin(candidate: unknown): string | null {
  if (typeof candidate !== "string") return null;
  try {
    const url = new URL(candidate);
    if (url.protocol !== "ws:" && url.protocol !== "wss:") return null;
    if (!LOOPBACK_HOSTS.has(url.hostname)) return null;
    if (url.username || url.password) return null;
    if ((url.pathname && url.pathname !== "/") || url.search || url.hash) return null;
    return `${url.protocol}//${url.host}`;
  } catch {
    return null;
  }
}

export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }

  isConflict(): boolean {
    return this.status === 409;
  }

  isUnauthorized(): boolean {
    return this.status === 401;
  }

  isForbidden(): boolean {
    return this.status === 403;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${getApiBaseUrl()}${path}`;
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init?.headers as Record<string, string>),
    [CLIENT_HEADER]: CLIENT_HEADER_VALUE,
  };

  const response = await fetch(url, {
    ...init,
    headers,
    credentials: "same-origin",
    cache: "no-store",
  });

  if (!response.ok) {
    let detail: unknown = null;
    let message = `Request failed with status ${response.status}`;
    try {
      detail = await response.json();
      if (
        detail &&
        typeof detail === "object" &&
        "detail" in detail &&
        typeof (detail as { detail: unknown }).detail === "string"
      ) {
        message = (detail as { detail: string }).detail;
      }
    } catch {
      // Ignore non-JSON error bodies
    }
    throw new ApiError(response.status, message, detail);
  }

  return (await response.json()) as T;
}

function buildQuery(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") {
      search.set(key, String(value));
    }
  }
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

export const meridianApi = {
  health(): Promise<HealthResponse> {
    return request<HealthResponse>("/health");
  },

  listAgents(): Promise<{ agents: AgentSummary[] }> {
    return request<{ agents: AgentSummary[] }>("/api/v1/agents");
  },

  probeAgent(
    agentId: AgentId,
    options?: { deep?: boolean }
  ): Promise<AgentSummary> {
    const qs = options?.deep ? "?deep=true" : "";
    return request<AgentSummary>(`/api/v1/agents/${agentId}/probe${qs}`, {
      method: "POST",
    });
  },

  createTask(payload: CreateTaskRequest): Promise<CreateTaskResponse> {
    return request<CreateTaskResponse>("/api/v1/tasks", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  listTasks(): Promise<{ tasks: TaskSummary[]; total: number }> {
    return request<{ tasks: TaskSummary[]; total: number }>("/api/v1/tasks");
  },

  listExecutions(params?: {
    status?: ExecutionStatus;
    mode?: ExecutionMode;
    limit?: number;
    offset?: number;
  }): Promise<{ executions: ExecutionSummary[]; total: number }> {
    const qs = buildQuery(params ?? {});
    return request<{ executions: ExecutionSummary[]; total: number }>(
      `/api/v1/executions${qs}`
    );
  },

  getExecution(executionId: string): Promise<ExecutionDetail> {
    return request<ExecutionDetail>(`/api/v1/executions/${executionId}`);
  },

  startExecution(executionId: string): Promise<ExecutionDetail> {
    return request<ExecutionDetail>(`/api/v1/executions/${executionId}/start`, {
      method: "POST",
    });
  },

  pauseExecution(executionId: string): Promise<ExecutionDetail> {
    return request<ExecutionDetail>(`/api/v1/executions/${executionId}/pause`, {
      method: "POST",
    });
  },

  resumeExecution(executionId: string): Promise<ExecutionDetail> {
    return request<ExecutionDetail>(`/api/v1/executions/${executionId}/resume`, {
      method: "POST",
    });
  },

  cancelExecution(executionId: string): Promise<ExecutionDetail> {
    return request<ExecutionDetail>(`/api/v1/executions/${executionId}/cancel`, {
      method: "POST",
    });
  },

  retryExecution(executionId: string): Promise<ExecutionDetail> {
    return request<ExecutionDetail>(`/api/v1/executions/${executionId}/retry`, {
      method: "POST",
    });
  },

  getExecutionLogs(
    executionId: string,
    params?: { after_seq?: number; limit?: number }
  ): Promise<{ logs: ExecutionLogEntry[] }> {
    const qs = buildQuery(params ?? {});
    return request<{ logs: ExecutionLogEntry[] }>(
      `/api/v1/executions/${executionId}/logs${qs}`
    );
  },

  acquireWsTicket(executionId: string): Promise<WsTicketResponse> {
    return request<WsTicketResponse>(
      `/api/v1/executions/${executionId}/ws-ticket`,
      { method: "POST" }
    );
  },

  listReviews(params?: {
    decision?: ReviewDecision;
    reviewer_agent?: AgentId;
  }): Promise<{ reviews: ReviewRecord[]; total: number }> {
    const qs = buildQuery(params ?? {});
    return request<{ reviews: ReviewRecord[]; total: number }>(
      `/api/v1/reviews${qs}`
    );
  },

  createReview(payload: CreateReviewRequest): Promise<ReviewRecord> {
    return request<ReviewRecord>("/api/v1/reviews", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  updateReview(
    reviewId: string,
    payload: UpdateReviewRequest
  ): Promise<ReviewRecord> {
    return request<ReviewRecord>(`/api/v1/reviews/${reviewId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },

  getAnalyticsSummary(): Promise<AnalyticsSummary> {
    return request<AnalyticsSummary>("/api/v1/analytics/summary");
  },

  listContext(params?: {
    execution_id?: string;
    author_agent?: AgentId;
    limit?: number;
  }): Promise<{ entries: SharedContextEntry[] }> {
    const qs = buildQuery(params ?? {});
    return request<{ entries: SharedContextEntry[] }>(`/api/v1/context${qs}`);
  },

  createContextEntry(
    payload: CreateContextEntryRequest
  ): Promise<SharedContextEntry> {
    return request<SharedContextEntry>("/api/v1/context", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
};
