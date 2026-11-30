import type {
  AgentId,
  AgentInstructionResponse,
  AgentMessage,
  AgentMessageCreateRequest,
  AgentMessageListResponse,
  AgentPanelListResponse,
  AgentPanelState,
  AgentSummary,
  AnalyticsSummary,
  ApprovalListResponse,
  ApprovalRecord,
  CreateContextEntryRequest,
  CreateReviewRequest,
  CreateTaskRequest,
  CreateTaskResponse,
  DiagnosticsHealth,
  PlanPreview,
  MemoryKind,
  MemoryEntry,
  GitDiffResponse,
  ExecutionDetail,
  ExecutionLogEntry,
  ExecutionMode,
  ExecutionStatus,
  ExecutionSummary,
  FollowUpResponse,
  GitConflictsResponse,
  GitStatusResponse,
  HealthResponse,
  PermissionProfile,
  ReviewDecision,
  ReviewRecord,
  SharedContextEntry,
  TaskSummary,
  TerminalLaunchResponse,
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

  getAgentPanels(): Promise<AgentPanelListResponse> {
    return request<AgentPanelListResponse>("/api/v1/agents/panels");
  },

  stopAgent(
    agentId: string
  ): Promise<{ status: string; agent_id: string; was_running: boolean }> {
    return request<{ status: string; agent_id: string; was_running: boolean }>(
      `/api/v1/agents/${agentId}/stop`,
      { method: "POST" }
    );
  },

  restartAgent(agentId: string): Promise<{ status: string; agent_id: string }> {
    return request<{ status: string; agent_id: string }>(
      `/api/v1/agents/${agentId}/restart`,
      { method: "POST" }
    );
  },

  launchAgentTerminal(agentId: string): Promise<TerminalLaunchResponse> {
    return request<TerminalLaunchResponse>(`/api/v1/agents/${agentId}/terminal`, {
      method: "POST",
    });
  },

  sendAgentInstruction(
    agentId: string,
    instruction: string,
    permissionProfile: PermissionProfile = "read_only",
    resumeSession = false
  ): Promise<AgentInstructionResponse> {
    return request<AgentInstructionResponse>(`/api/v1/agents/${agentId}/instruction`, {
      method: "POST",
      body: JSON.stringify({
        instruction,
        permission_profile: permissionProfile,
        resume_session: resumeSession,
      }),
    });
  },

  approveExecution(executionId: string, note?: string): Promise<ExecutionDetail> {
    return request<ExecutionDetail>(`/api/v1/executions/${executionId}/approve`, {
      method: "POST",
      body: JSON.stringify({ note: note ?? null }),
    });
  },

  rejectExecution(executionId: string, note?: string): Promise<ExecutionDetail> {
    return request<ExecutionDetail>(`/api/v1/executions/${executionId}/reject`, {
      method: "POST",
      body: JSON.stringify({ note: note ?? null }),
    });
  },

  followUp(
    executionId: string,
    agentId: AgentId,
    instruction: string,
    permissionProfile: PermissionProfile = "read_only"
  ): Promise<FollowUpResponse> {
    return request<FollowUpResponse>(`/api/v1/executions/${executionId}/follow-up`, {
      method: "POST",
      body: JSON.stringify({ agent_id: agentId, instruction, permission_profile: permissionProfile }),
    });
  },

  listMessages(params?: {
    task_id?: string;
    execution_id?: string;
    agent?: string;
    message_type?: string;
    limit?: number;
  }): Promise<AgentMessageListResponse> {
    const qs = buildQuery(params ?? {});
    return request<AgentMessageListResponse>(`/api/v1/messages${qs}`);
  },

  postMessage(payload: AgentMessageCreateRequest): Promise<AgentMessage> {
    return request<AgentMessage>("/api/v1/messages", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  getGitStatus(target?: string): Promise<GitStatusResponse> {
    const qs = buildQuery({ target });
    return request<GitStatusResponse>(`/api/v1/git/status${qs}`);
  },

  getGitConflicts(target?: string): Promise<GitConflictsResponse> {
    const qs = buildQuery({ target });
    return request<GitConflictsResponse>(`/api/v1/git/conflicts${qs}`);
  },

  previewPlan(payload: CreateTaskRequest): Promise<PlanPreview> {
    return request<PlanPreview>("/api/v1/tasks/plan", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  listMemory(params?: { q?: string; kind?: string; status?: string; limit?: number }): Promise<{
    entries: MemoryEntry[];
    total: number;
  }> {
    const qs = buildQuery(params ?? {});
    return request<{ entries: MemoryEntry[]; total: number }>(`/api/v1/memory${qs}`);
  },

  createMemory(payload: {
    kind: MemoryKind;
    title: string;
    content: string;
    status?: "fact" | "proposal";
    source_files?: string[];
    tags?: string[];
  }): Promise<MemoryEntry> {
    return request<MemoryEntry>("/api/v1/memory", { method: "POST", body: JSON.stringify(payload) });
  },

  updateMemory(entryId: string, payload: { status?: "fact" | "proposal" | "outdated"; tags?: string[] }): Promise<MemoryEntry> {
    return request<MemoryEntry>(`/api/v1/memory/${entryId}`, { method: "PATCH", body: JSON.stringify(payload) });
  },

  supersedeMemory(entryId: string, payload: { content: string; title?: string; status?: "fact" | "proposal" }): Promise<MemoryEntry> {
    return request<MemoryEntry>(`/api/v1/memory/${entryId}/supersede`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  getGitDiff(agent: AgentId, path?: string): Promise<GitDiffResponse> {
    const qs = buildQuery({ agent, path });
    return request<GitDiffResponse>(`/api/v1/git/diff${qs}`);
  },

  getDiagnosticsHealth(): Promise<DiagnosticsHealth> {
    return request<DiagnosticsHealth>("/api/v1/diagnostics/health");
  },

  acquireTerminalWsTicket(): Promise<WsTicketResponse> {
    return request<WsTicketResponse>("/api/v1/agents/ws-ticket", {
      method: "POST",
    });
  },

  listApprovals(params?: { status?: string; execution_id?: string }): Promise<ApprovalListResponse> {
    const qs = buildQuery(params ?? {});
    return request<ApprovalListResponse>(`/api/v1/approvals${qs}`);
  },

  submitApprovalDecision(
    approvalId: string,
    decision: { decision: "approved" | "rejected"; note?: string }
  ): Promise<ApprovalRecord> {
    return request<ApprovalRecord>(`/api/v1/approvals/${approvalId}/decision`, {
      method: "POST",
      body: JSON.stringify(decision),
    });
  },
};

export const api = meridianApi;
