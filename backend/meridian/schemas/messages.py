"""Agent communication, approval and follow-up schemas."""

from datetime import datetime

from pydantic import BaseModel, Field

from meridian.schemas.enums import AgentId, MessageStatus, MessageType, PermissionProfile

PARTIES = r"^(claude|gemini|antigravity|meridian|user|all)$"


class AgentMessage(BaseModel):
    id: str
    task_id: str
    execution_id: str | None = None
    step_id: str | None = None
    sender: str
    recipient: str
    message_type: MessageType
    content: str
    related_files: list[str] = Field(default_factory=list)
    status: MessageStatus
    parent_message_id: str | None = None
    created_at: datetime


class AgentMessageListResponse(BaseModel):
    messages: list[AgentMessage]
    total: int


class AgentMessageCreateRequest(BaseModel):
    """A message posted by the user (or on an agent's behalf) into a task's thread."""

    task_id: str
    execution_id: str | None = None
    # Agents' messages are produced by the orchestrator from real CLI output; an API
    # caller is always the user and cannot post in an agent's name.
    sender: str = Field("user", pattern=r"^user$")
    recipient: str = Field(..., pattern=PARTIES)
    parent_message_id: str | None = Field(None, max_length=36)
    message_type: MessageType
    content: str = Field(..., min_length=1, max_length=20_000)
    related_files: list[str] = Field(default_factory=list, max_length=200)


class AgentMessageUpdateRequest(BaseModel):
    status: MessageStatus


class ApprovalRequest(BaseModel):
    note: str | None = Field(None, max_length=2_000)


class FollowUpRequest(BaseModel):
    agent_id: AgentId
    instruction: str = Field(..., min_length=1, max_length=100_000)
    permission_profile: PermissionProfile = PermissionProfile.READ_ONLY
    require_approval: bool = False


class FollowUpResponse(BaseModel):
    task_id: str
    execution_id: str
    resumed_session: bool
