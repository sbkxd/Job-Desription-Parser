"""Human-in-the-Loop approval lifecycle service with strict ownership & state checks."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import (
    AgentExecution,
    HumanApproval,
    HumanApprovalStatus,
)
from app.orchestration.monitoring.monitor import AuditEventType, ExecutionMonitorService
from app.orchestration.state.landr_state import (
    AgentName,
    ApprovalType,
    redact_sensitive_data,
)


class ApprovalNotFoundError(LookupError):
    """Raised when an approval record does not exist."""


class ApprovalPermissionError(PermissionError):
    """Raised when an unauthorized user attempts to view or respond to an approval."""


class ApprovalStateError(ValueError):
    """Raised when an approval is duplicate, stale, or mismatched with its execution."""


class ApprovalService:
    """Manages persistent human approval requests and secure decision validation."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.monitor = ExecutionMonitorService(session)

    async def create_approval_request(
        self,
        execution_id: UUID,
        user_id: str,
        thread_id: str,
        approval_type: ApprovalType,
        requested_action: str,
        reason: str,
        context_summary: Optional[Dict[str, Any]] = None,
    ) -> HumanApproval:
        """Persist a new PENDING HumanApproval and record audit events."""
        safe_ctx = (
            redact_sensitive_data(context_summary)
            if context_summary is not None
            else None
        )
        approval = HumanApproval(
            execution_id=execution_id,
            user_id=user_id,
            thread_id=thread_id,
            approval_type=approval_type.value,
            requested_action=requested_action,
            reason=reason,
            context_summary=safe_ctx,
            status=HumanApprovalStatus.PENDING,
        )
        self.session.add(approval)
        await self.session.flush()

        await self.monitor.record_event(
            execution_id=execution_id,
            thread_id=thread_id,
            event_type=AuditEventType.APPROVAL_REQUESTED,
            agent_name=AgentName.ORCHESTRATOR.value,
            description=f"Human approval requested ({approval_type.value}): {requested_action}",
            metadata={
                "approval_id": str(approval.id),
                "approval_type": approval_type.value,
            },
        )
        return approval

    async def list_pending_for_user(
        self, user_id: str, limit: int = 50
    ) -> List[HumanApproval]:
        """Return only PENDING approvals owned by the authenticated user."""
        stmt = (
            select(HumanApproval)
            .where(
                HumanApproval.user_id == user_id,
                HumanApproval.status == HumanApprovalStatus.PENDING,
            )
            .order_by(HumanApproval.requested_at.desc())
            .limit(limit)
        )
        res = await self.session.execute(stmt)
        return list(res.scalars().all())

    async def respond_to_approval(
        self,
        approval_id: UUID,
        responding_user_id: str,
        approved: bool,
        comments: Optional[str] = None,
    ) -> HumanApproval:
        """Validate ownership, binding, and freshness, then record approval/rejection."""
        approval = await self.session.get(HumanApproval, approval_id)
        if approval is None:
            raise ApprovalNotFoundError(f"Approval '{approval_id}' not found.")

        # 1. Ownership check on both approval and parent execution
        if approval.user_id != responding_user_id:
            raise ApprovalPermissionError(
                "User is not authorized to respond to this approval request."
            )

        execution = await self.session.get(AgentExecution, approval.execution_id)
        if execution is None or execution.user_id != responding_user_id:
            raise ApprovalPermissionError(
                "Approval execution ownership verification failed."
            )

        # 2. Thread binding validation
        if execution.thread_id != approval.thread_id:
            raise ApprovalStateError(
                "Approval thread_id does not match parent execution thread_id."
            )

        # 3. Duplicate / stale response protection
        if approval.status != HumanApprovalStatus.PENDING:
            raise ApprovalStateError(
                f"Approval '{approval_id}' is no longer pending (status={approval.status.value})."
            )

        approval.status = (
            HumanApprovalStatus.APPROVED if approved else HumanApprovalStatus.REJECTED
        )
        approval.responded_at = datetime.now(timezone.utc)
        approval.responding_user_id = responding_user_id
        approval.user_comments = (
            str(redact_sensitive_data(comments, max_str_len=500))
            if comments is not None
            else None
        )
        await self.session.flush()

        await self.monitor.record_event(
            execution_id=approval.execution_id,
            thread_id=approval.thread_id,
            event_type=(
                AuditEventType.APPROVAL_GRANTED
                if approved
                else AuditEventType.APPROVAL_REJECTED
            ),
            agent_name=AgentName.ORCHESTRATOR.value,
            description=(f"Approval {'granted' if approved else 'rejected'} by user."),
            metadata={"approval_id": str(approval.id), "approved": approved},
        )
        return approval
