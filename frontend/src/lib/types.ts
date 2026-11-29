export type AgentId = "claude" | "gemini" | "antigravity";

export type AgentHealth = "ready" | "busy" | "unavailable" | "degraded";

export type ExecutionMode =
  | "single"
  | "parallel"
  | "pipeline"
  | "cross_review"
  | "consensus";

export type ExecutionStatus =
  | "pending"
  | "running"
  | "paused"
  | "completed"
  | "failed"
  | "cancelled";

export type StepStatus =
  | "pending"
  | "running"
  | "completed"
  | "failed"
  | "skipped"
  | "cancelled";

export type ReviewDecision =
  | "pending"
  | "approved"
  | "changes_requested"
  | "rejected";

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  meridian_home: string;
  database: string;
}

export interface AgentSummary {
  id: AgentId;
  name: string;
  role: string;
  cli_command: string;
  cli_version: string | null;
  available: boolean;
  health: AgentHealth;
  branch: string;
  worktree_path: string;
  capabilities: string[];
  provider?: string | null;
  model?: string | null;
  model_verified?: boolean;
  auth_profile?: string | null;
  health_detail?: string | null;
  last_probed_at?: string | null;
}

export interface TaskSummary {
  id: string;
  title: string;
  prompt: string;
  mode: ExecutionMode;
  status: ExecutionStatus;
  created_at: string;
}

export interface ExecutionStep {
  id: string;
  execution_id: string;
  step_index: number;
  step_order?: number;
  name: string;
  agent_id: AgentId;
  status: StepStatus;
  input_tokens?: number;
  output_tokens?: number;
  estimated_cost_usd?: number;
  duration_ms?: number | null;
  started_at?: string | null;
  completed_at?: string | null;
  output_summary?: string | null;
  output_text?: string | null;
  error_message?: string | null;
}

export interface UsageSummary {
  input_tokens: number;
  output_tokens: number;
  estimated_cost_usd: number;
  duration_ms: number;
  /** Bases present in this summary; cost totals include only "estimated" records. */
  cost_bases: CostBasis[];
}

export interface ExecutionSummary {
  id: string;
  task_id: string;
  task_title?: string | null;
  mode: ExecutionMode;
  status: ExecutionStatus;
  started_at: string | null;
  completed_at: string | null;
  steps: ExecutionStep[];
  active_step_ids?: string[];
  lifecycle_note?: string | null;
}

export interface ExecutionDetail extends ExecutionSummary {
  reviews: ReviewRecord[];
  usage_summary?: UsageSummary;
}

export type CostBasis = "estimated" | "unreliable" | "unavailable";

/** Returned by the BFF for POST /api/v1/executions/{id}/ws-ticket. */
export interface WsTicketResponse {
  ticket: string;
  expires_in: number;
  subprotocols: string[];
  url: string;
  /** Added server-side by the BFF from the validated backend origin. */
  ws_origin: string;
}

export interface CreateTaskRequest {
  title: string;
  prompt: string;
  mode: ExecutionMode;
  primary_agent: AgentId;
  reviewer_agent?: AgentId | null;
  target_agents: AgentId[];
  auto_start: boolean;
  metadata?: Record<string, unknown>;
}

export interface CreateTaskResponse {
  task: TaskSummary;
  execution: ExecutionDetail;
}

export interface ExecutionLogEntry {
  seq: number;
  execution_id: string;
  step_id?: string | null;
  agent_id?: AgentId | null;
  stream: "stdout" | "stderr" | "system";
  message: string;
  timestamp: string;
}

export type StreamEventType =
  | "log"
  | "step_update"
  | "execution_status"
  | "heartbeat";

export interface StreamEvent {
  type: StreamEventType;
  payload: Record<string, unknown>;
  timestamp: string;
}

export interface ReviewFinding {
  severity: "info" | "warning" | "error";
  file?: string | null;
  line?: number | null;
  message: string;
}

export interface ReviewRecord {
  id: string;
  execution_id: string;
  step_id: string | null;
  author_agent: AgentId;
  reviewer_agent: AgentId;
  decision: ReviewDecision;
  summary: string;
  findings: ReviewFinding[];
  created_at: string;
  updated_at?: string;
}

export interface CreateReviewRequest {
  execution_id: string;
  step_id: string | null;
  author_agent: AgentId;
  reviewer_agent: AgentId;
  decision: ReviewDecision;
  summary: string;
  findings: ReviewFinding[];
}

export interface UpdateReviewRequest {
  decision?: ReviewDecision;
  summary?: string;
  findings?: ReviewFinding[];
}

export interface AgentAnalytics {
  agent_id: AgentId;
  executions: number;
  input_tokens: number;
  output_tokens: number;
  estimated_cost_usd: number;
  avg_duration_ms: number;
  success_rate: number;
}

export interface AnalyticsSummary {
  total_executions: number;
  completed_executions: number;
  failed_executions: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_estimated_cost_usd: number;
  avg_duration_ms: number;
  by_agent: AgentAnalytics[];
  cost_is_partial?: boolean;
}

export interface SharedContextEntry {
  id: string;
  execution_id: string | null;
  author_agent: AgentId;
  topic: string;
  content: string;
  created_at: string;
}

export interface CreateContextEntryRequest {
  execution_id: string | null;
  author_agent: AgentId;
  topic: string;
  content: string;
}
