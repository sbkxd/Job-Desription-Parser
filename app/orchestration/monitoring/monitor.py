"""Execution monitoring and redacted database audit trail for Landr."""

import enum
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.logging.logger import get_logger
from app.models.models import (
    AgentAuditEvent,
    AgentExecution,
    AgentExecutionStatus,
    ToolExecution,
)
from app.orchestration.state.landr_state import redact_sensitive_data

logger = get_logger(__name__)


class AuditEventType(str, enum.Enum):
    WORKFLOW_STARTED = "workflow_started"
    AGENT_SELECTED = "agent_selected"
    AGENT_STARTED = "agent_started"
    AGENT_COMPLETED = "agent_completed"
    TOOL_SELECTED = "tool_selected"
    TOOL_INVOKED = "tool_invoked"
    TOOL_COMPLETED = "tool_completed"
    TOOL_FAILED = "tool_failed"
    DECISION_RECORDED = "decision_recorded"
    CLARIFICATION_REQUESTED = "clarification_requested"
    APPROVAL_REQUESTED = "approval_requested"
    APPROVAL_GRANTED = "approval_granted"
    APPROVAL_REJECTED = "approval_rejected"
    WORKFLOW_PAUSED = "workflow_paused"
    WORKFLOW_RESUMED = "workflow_resumed"
    WORKFLOW_COMPLETED = "workflow_completed"
    WORKFLOW_FAILED = "workflow_failed"


class ExecutionMonitorService:
    """Connects Landr orchestrator, tool registry, and PostgreSQL audit persistence."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_execution(
        self,
        user_id: str,
        thread_id: str,
        agent_name: str,
        task_type: str,
        input_summary: Optional[str] = None,
        parent_execution_id: Optional[UUID] = None,
        model_identifier: Optional[str] = None,
    ) -> AgentExecution:
        """Create and persist a new AgentExecution record."""
        safe_input = (
            redact_sensitive_data(input_summary, max_str_len=300)
            if input_summary
            else None
        )
        now = datetime.now(timezone.utc)
        execution = AgentExecution(
            user_id=user_id,
            thread_id=thread_id,
            parent_execution_id=parent_execution_id,
            agent_name=agent_name,
            task_type=task_type,
            input_summary=safe_input,
            status=AgentExecutionStatus.RUNNING,
            started_at=now,
            model_identifier=model_identifier,
        )
        self.session.add(execution)
        await self.session.flush()
        logger.info(
            "agent_execution_created",
            execution_id=str(execution.id),
            thread_id=thread_id,
            agent_name=agent_name,
            task_type=task_type,
        )
        return execution

    async def update_execution_status(
        self,
        execution_id: UUID,
        status: AgentExecutionStatus,
        result_summary: Optional[Dict[str, Any]] = None,
        error_summary: Optional[str] = None,
        model_identifier: Optional[str] = None,
        prompt_tokens: Optional[int] = None,
        completion_tokens: Optional[int] = None,
        total_tokens: Optional[int] = None,
    ) -> Optional[AgentExecution]:
        """Update execution lifecycle status, duration, usage, and safe summary."""
        execution = await self.session.get(AgentExecution, execution_id)
        if execution is None:
            return None

        execution.status = status
        now = datetime.now(timezone.utc)
        if status in {
            AgentExecutionStatus.COMPLETED,
            AgentExecutionStatus.FAILED,
            AgentExecutionStatus.CANCELLED,
        }:
            execution.completed_at = now
            if execution.started_at is not None:
                started = (
                    execution.started_at
                    if execution.started_at.tzinfo is not None
                    else execution.started_at.replace(tzinfo=timezone.utc)
                )
                execution.duration_ms = round(
                    (now - started).total_seconds() * 1000.0, 2
                )

        if result_summary is not None:
            execution.result_summary = redact_sensitive_data(result_summary)
        if error_summary is not None:
            execution.error_summary = redact_sensitive_data(
                error_summary, max_str_len=500
            )
        if model_identifier is not None:
            execution.model_identifier = model_identifier
        if prompt_tokens is not None:
            execution.prompt_tokens = (execution.prompt_tokens or 0) + prompt_tokens
        if completion_tokens is not None:
            execution.completion_tokens = (
                execution.completion_tokens or 0
            ) + completion_tokens
        if total_tokens is not None:
            execution.total_tokens = (execution.total_tokens or 0) + total_tokens

        await self.session.flush()
        logger.info(
            "agent_execution_updated",
            execution_id=str(execution_id),
            status=status.value,
            duration_ms=execution.duration_ms,
        )
        return execution

    async def record_event(
        self,
        execution_id: UUID,
        thread_id: str,
        event_type: AuditEventType,
        agent_name: str,
        description: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> AgentAuditEvent:
        """Persist a redacted audit event for an execution."""
        safe_meta = redact_sensitive_data(metadata) if metadata is not None else None
        safe_desc = str(redact_sensitive_data(description, max_str_len=500))
        event = AgentAuditEvent(
            execution_id=execution_id,
            thread_id=thread_id,
            event_type=event_type.value,
            agent_name=agent_name,
            description=safe_desc,
            event_metadata=safe_meta,
        )
        self.session.add(event)
        await self.session.flush()
        logger.info(
            "agent_audit_event",
            execution_id=str(execution_id),
            thread_id=thread_id,
            event_type=event_type.value,
            agent_name=agent_name,
        )
        return event

    async def record_tool_start(
        self,
        execution_id: UUID,
        thread_id: str,
        tool_name: str,
        input_summary: Dict[str, Any],
    ) -> ToolExecution:
        """Create a ToolExecution row at tool invocation start."""
        record = ToolExecution(
            execution_id=execution_id,
            thread_id=thread_id,
            tool_name=tool_name,
            input_summary=redact_sensitive_data(input_summary),
            status="started",
            started_at=datetime.now(timezone.utc),
        )
        self.session.add(record)
        await self.session.flush()
        return record

    async def record_tool_finish(
        self,
        tool_exec_id: UUID,
        status: str,
        duration_ms: float,
        output_summary: Optional[Dict[str, Any]] = None,
        error_summary: Optional[str] = None,
    ) -> Optional[ToolExecution]:
        """Finalize a ToolExecution row with redacted output or error."""
        record = await self.session.get(ToolExecution, tool_exec_id)
        if record is None:
            return None
        record.status = status
        record.completed_at = datetime.now(timezone.utc)
        record.duration_ms = round(duration_ms, 2)
        if output_summary is not None:
            record.output_summary = redact_sensitive_data(output_summary)
        if error_summary is not None:
            record.error_summary = str(
                redact_sensitive_data(error_summary, max_str_len=500)
            )
        await self.session.flush()
        return record

    async def get_execution_for_user(
        self, execution_id: UUID, user_id: str
    ) -> Optional[AgentExecution]:
        """Retrieve an execution only if it belongs to the authenticated user."""
        stmt = select(AgentExecution).where(
            AgentExecution.id == execution_id,
            AgentExecution.user_id == user_id,
        )
        res = await self.session.execute(stmt)
        return res.scalars().first()

    async def list_executions_for_user(
        self, user_id: str, limit: int = 50, offset: int = 0
    ) -> List[AgentExecution]:
        """List execution history for an authorized user."""
        stmt = (
            select(AgentExecution)
            .where(AgentExecution.user_id == user_id)
            .order_by(AgentExecution.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        res = await self.session.execute(stmt)
        return list(res.scalars().all())

    async def get_events_for_execution(
        self, execution_id: UUID, user_id: str
    ) -> List[AgentAuditEvent]:
        """Return ordered audit events for an execution owned by user_id."""
        execution = await self.get_execution_for_user(execution_id, user_id)
        if execution is None:
            return []
        stmt = (
            select(AgentAuditEvent)
            .where(AgentAuditEvent.execution_id == execution_id)
            .order_by(AgentAuditEvent.timestamp.asc())
        )
        res = await self.session.execute(stmt)
        return list(res.scalars().all())
