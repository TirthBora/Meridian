export type AgentId = "claude" | "gemini" | "antigravity";

export type AgentHealth = "ready" | "busy" | "unavailable" | "degraded" | "paused";

export type ExecutionMode =
  | "single"
  | "individual"
  | "parallel"
  | "pipeline"
  | "cross_review"
  | "collaborative"
  | "consensus"
  | "auto";

export type ExecutionStatus =
  | "queued"
  | "pending"
  | "running"
  | "reviewing"
  | "waiting_for_approval"
  | "paused"
  | "completed"
  | "failed"
  | "cancelled"
  | "interrupted";

export const ACTIVE_STATUSES: ExecutionStatus[] = ["queued", "running", "reviewing", "paused"];
export const TERMINAL_STATUSES: ExecutionStatus[] = ["completed", "failed", "cancelled", "interrupted"];

export type ApprovalStatus = "pending" | "approved" | "rejected" | "expired" | "superseded";

export type PermissionProfile = "read_only" | "workspace_edit";

export type MessageType =
  | "task_assignment"
  | "plan"
  | "finding"
  | "review"
  | "question"
  | "response"
  | "decision"
  | "test_result"
  | "integration_result"
  | "escalation";

export type MessageStatus = "open" | "acknowledged" | "resolved";

export interface ApprovalRecord {
  id: string;
  task_id?: string | null;
  execution_id?: string | null;
  operation_type: string;
  description: string;
  target_resource: string;
  reasons: string[];
  risk: "high" | "medium" | "low" | string;
  requested_by: string;
  requested_by_agent: string;
  status: ApprovalStatus;
  decided_by?: string | null;
  decision_note?: string | null;
  created_at: string;
  expires_at?: string | null;
  decided_at?: string | null;
  resolved_at?: string | null;
}

export interface ApprovalListResponse {
  approvals: ApprovalRecord[];
  total: number;
  pending_count: number;
}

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
  paused?: boolean;
  paused_reason?: string | null;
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
  step_type?: string;
  prompt?: string;
  exit_code?: number | null;
  pid?: number | null;
  session_id?: string | null;
  model?: string | null;
  cost_basis?: CostBasis | null;
  reported_cost_usd?: number | null;
}

export interface UsageSummary {
  input_tokens: number;
  output_tokens: number;
  estimated_cost_usd: number;
  duration_ms: number;
  /** Bases present in this summary; cost totals include only "estimated" records. */
  cost_bases: CostBasis[];
  /** CLI-reported cost figures that are not spend (informational only). */
  reported_cost_usd?: number;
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
  error_message?: string | null;
  created_at?: string;
  parent_execution_id?: string | null;
  permission_profile?: PermissionProfile | string;
  approval_reasons?: string[];
  approved?: boolean;
}

export interface ExecutionDetail extends ExecutionSummary {
  reviews: ReviewRecord[];
  usage_summary?: UsageSummary;
}

export type CostBasis = "estimated" | "unreliable" | "unavailable" | "subscription";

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
  primary_agent: AgentId | null;
  reviewer_agent?: AgentId | null;
  target_agents: AgentId[];
  auto_start: boolean;
  metadata?: Record<string, unknown>;
  permission_profile?: PermissionProfile;
  revise_after_review?: boolean;
  require_approval?: boolean;
  review_rounds?: number;
  verify_tests?: boolean;
}

export interface TaskAnalysis {
  kind: string;
  kinds: string[];
  complexity: "simple" | "moderate" | "complex";
  mode: ExecutionMode;
  primary_agent: AgentId;
  reviewer_agent: AgentId | null;
  target_agents: AgentId[];
  revise_after_review: boolean;
  review_rounds: number;
  relevant_files: string[];
  rationale: string[];
}

export interface PlanPreview {
  mode: ExecutionMode;
  primary_agent: AgentId | null;
  analysis: TaskAnalysis | null;
  approval_reasons: string[];
  relevant_files: string[];
  steps: { order: number; agent_id: AgentId; step_type: string; depends_on: number[] }[];
}

export type MemoryKind =
  | "adr"
  | "decision"
  | "architecture"
  | "repository_structure"
  | "known_bug"
  | "resolved_bug"
  | "api_contract"
  | "convention"
  | "test_instructions"
  | "worktree_ownership"
  | "tech_debt"
  | "review_finding"
  | "implementation_note";

export type MemoryStatus = "fact" | "proposal" | "outdated" | "superseded";

export interface MemoryEntry {
  id: string;
  kind: MemoryKind;
  title: string;
  content: string;
  status: MemoryStatus;
  freshness: "current" | "possibly_outdated" | "unknown" | "outdated" | "superseded";
  source_files: string[];
  tags: string[];
  author: string;
  source_task_id?: string | null;
  source_execution_id?: string | null;
  git_commit?: string | null;
  supersedes_id?: string | null;
  created_at: string;
  updated_at: string;
}

export interface GitDiffResponse {
  agent: AgentId;
  path: string | null;
  diff: string;
  truncated: boolean;
  note: string;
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
  | "heartbeat"
  | "message";

export interface StreamEvent {
  type: StreamEventType;
  payload: Record<string, unknown>;
  timestamp: string;
}

export type FindingSeverity = "critical" | "high" | "medium" | "low" | "info";
export type FindingResolution = "open" | "accepted" | "rejected" | "fixed" | "verified" | "unresolved";

export interface ReviewFinding {
  severity: FindingSeverity;
  file?: string | null;
  line?: number | null;
  message: string;
  category?: string | null;
  suggestion?: string | null;
  evidence?: string | null;
  impact?: string | null;
  reproduction?: string | null;
  recommendation?: string | null;
  resolution?: FindingResolution;
  resolution_note?: string | null;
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
  steps?: number;
  cache_read_tokens?: number;
  cache_write_tokens?: number;
  requests?: number;
  cost_bases?: CostBasis[];
  completed_steps?: number;
  failed_steps?: number;
  cancelled_steps?: number;
  retried_executions?: number;
  total_duration_ms?: number;
  providers?: string[];
  models?: string[];
  usage_unreported_steps?: number;
  reported_cost_usd?: number;
  billing_note?: string;
  paused?: boolean;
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
  cancelled_executions?: number;
  interrupted_executions?: number;
  active_executions?: number;
  retried_executions?: number;
  usage_errors?: number;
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

export interface AgentPanelState {
  agent_id: AgentId | string;
  name: string;
  cli_command: string;
  provider: string;
  account: string;
  config_dir?: string;
  worktree_path: string;
  branch: string;
  status: "idle" | "running" | "paused" | "stopped" | "error";
  pid: number | null;
  session_id?: string | null;
  active_task_id: string | null;
  active_task_title: string | null;
  active_mode: string | null;
  current_activity: string;
  last_error: string | null;
  recent_logs: Array<{
    stream: "stdout" | "stderr" | "system";
    text: string;
    timestamp: string;
  }>;
  last_probed_at: string | null;
}

export interface AgentPanelListResponse {
  panels: AgentPanelState[];
}

export interface TerminalLaunchResponse {
  status: string;
  agent_id: string;
  detail: string;
}

export interface DispatchInstructionPayload {
  instruction: string;
  target_agents?: AgentId[];
  mode?: ExecutionMode;
  primary_agent?: AgentId;
  reviewer_agent?: AgentId;
}


export interface AgentMessage {
  id: string;
  task_id: string;
  execution_id: string | null;
  step_id: string | null;
  sender: string;
  recipient: string;
  message_type: MessageType;
  content: string;
  related_files: string[];
  status: MessageStatus;
  parent_message_id?: string | null;
  created_at: string;
}

export interface AgentMessageListResponse {
  messages: AgentMessage[];
  total: number;
}

export interface AgentMessageCreateRequest {
  task_id: string;
  execution_id?: string | null;
  sender?: string;
  recipient: string;
  message_type: MessageType;
  content: string;
  related_files?: string[];
  parent_message_id?: string | null;
}

export interface FollowUpResponse {
  task_id: string;
  execution_id: string;
  resumed_session: boolean;
}

export interface AgentInstructionResponse {
  agent_id: string;
  task_id: string;
  execution_id: string;
  status: ExecutionStatus;
  resumed_session: boolean;
}

export interface WorktreeStatus {
  agent_id: string;
  path: string;
  expected_branch: string;
  is_git: boolean;
  branch: string | null;
  head: string | null;
  branch_ok: boolean;
  ahead: number | null;
  behind: number | null;
  dirty_files: string[];
  dirty_count: number;
  error: string | null;
}

export interface GitStatusResponse {
  target: string;
  worktrees: WorktreeStatus[];
}

export interface ConflictPair {
  left: string;
  right: string;
  conflicted_files: string[];
  clean: boolean;
  error: string | null;
}

export interface GitConflictsResponse {
  target: string;
  pairs: ConflictPair[];
  overlapping_uncommitted: Record<string, string[]>;
  has_conflicts: boolean;
  note: string;
}

export type ComponentStatus = "healthy" | "degraded" | "offline" | "misconfigured" | "paused";

export interface HealthComponent {
  name: string;
  status: ComponentStatus;
  detail: string;
  remediation: string | null;
  [extra: string]: unknown;
}

export interface DiagnosticsHealth {
  status: ComponentStatus;
  checked_at: string;
  components: HealthComponent[];
}
