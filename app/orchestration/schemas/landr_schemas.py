"""Pydantic API contracts for Landr central orchestration, executions, and approvals."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.orchestration.state.landr_state import TaskType


class StartWorkflowRequest(BaseModel):
    user_request: str = Field(..., min_length=1, max_length=2000)
    task_type: TaskType = Field(default=TaskType.INFRASTRUCTURE_DEMO)
    thread_id: Optional[str] = Field(default=None, max_length=256)
    candidate_id: Optional[str] = Field(default=None, max_length=256)


class ApprovalResponseRequest(BaseModel):
    approved: bool
    comments: Optional[str] = Field(default=None, max_length=1000)


class ApprovalSummary(BaseModel):
    id: UUID
    execution_id: UUID
    thread_id: str
    approval_type: str
    requested_action: str
    reason: str
    context_summary: Optional[Dict[str, Any]] = None
    status: str
    requested_at: datetime
    responded_at: Optional[datetime] = None
    user_comments: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class AuditEventSummary(BaseModel):
    id: UUID
    execution_id: UUID
    thread_id: str
    event_type: str
    agent_name: str
    description: str
    event_metadata: Optional[Dict[str, Any]] = None
    timestamp: datetime

    model_config = ConfigDict(from_attributes=True)


class ExecutionResponse(BaseModel):
    id: UUID
    user_id: str
    thread_id: str
    agent_name: str
    task_type: str
    status: str
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    duration_ms: Optional[float] = None
    model_identifier: Optional[str] = None
    total_tokens: Optional[int] = None
    error_summary: Optional[str] = None
    result_summary: Optional[Dict[str, Any]] = None
    pending_approval: Optional[ApprovalSummary] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class WorkflowStatusResponse(BaseModel):
    thread_id: str
    execution_id: UUID
    status: str
    next_nodes: List[str] = Field(default_factory=list)
    has_pending_interrupt: bool = False
    final_result: Optional[Dict[str, Any]] = None
