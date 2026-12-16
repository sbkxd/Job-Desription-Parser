"""Service coordinating Landr LangGraph execution, PostgreSQL persistence, and HITL resume."""

import uuid
from typing import Any, Dict, Optional, Set
from uuid import UUID

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.types import Command
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import LLMProvider
from app.models.models import AgentExecutionStatus
from app.orchestration.approvals.service import ApprovalService
from app.orchestration.graph.landr_graph import build_landr_orchestrator_graph
from app.orchestration.monitoring.monitor import AuditEventType, ExecutionMonitorService
from app.orchestration.schemas.landr_schemas import (
    ApprovalSummary,
    ExecutionResponse,
    WorkflowStatusResponse,
)
from app.orchestration.state.landr_state import (
    AgentName,
    ApprovalType,
    ExecutionStatus,
    LandrStateModel,
    TaskType,
)
from app.orchestration.tools.infra_tools import build_default_tool_registry
from app.orchestration.tools.registry import CentralToolRegistry


class LandrOrchestratorService:
    """High-level coordinator connecting Landr graph, checkpointer, monitor, and approvals."""

    def __init__(
        self,
        session: AsyncSession,
        checkpointer: Optional[BaseCheckpointSaver[Any]] = None,
        tool_registry: Optional[CentralToolRegistry] = None,
        llm_provider: Optional[LLMProvider] = None,
    ) -> None:
        self.session = session
        self.monitor = ExecutionMonitorService(session)
        self.approvals = ApprovalService(session)
        self.tool_registry = tool_registry or build_default_tool_registry()
        self.graph = build_landr_orchestrator_graph(
            tool_registry=self.tool_registry,
            checkpointer=checkpointer,
            llm_provider=llm_provider,
        )

    @staticmethod
    def _extract_interrupt(snapshot: Any) -> Optional[Dict[str, Any]]:
        tasks = getattr(snapshot, "tasks", None) or ()
        for task in tasks:
            interrupts = getattr(task, "interrupts", None) or ()
            if interrupts:
                val = getattr(interrupts[0], "value", None)
                if isinstance(val, dict):
                    return val
        return None

    async def start_workflow(
        self,
        user_id: str,
        user_request: str,
        task_type: TaskType = TaskType.INFRASTRUCTURE_DEMO,
        thread_id: Optional[str] = None,
        candidate_id: Optional[str] = None,
        user_permissions: Optional[Set[str]] = None,
    ) -> ExecutionResponse:
        """Initialize shared state, persist AgentExecution, and run until completion or interrupt."""
        resolved_thread = thread_id or str(uuid.uuid4())
        execution = await self.monitor.create_execution(
            user_id=user_id,
            thread_id=resolved_thread,
            agent_name=AgentName.ORCHESTRATOR.value,
            task_type=task_type.value,
            input_summary=user_request,
        )

        await self.monitor.record_event(
            execution_id=execution.id,
            thread_id=resolved_thread,
            event_type=AuditEventType.WORKFLOW_STARTED,
            agent_name=AgentName.ORCHESTRATOR.value,
            description=f"Workflow started for task_type={task_type.value}",
        )

        state_model = LandrStateModel(
            thread_id=resolved_thread,
            run_id=str(execution.id),
            user_id=user_id,
            candidate_id=candidate_id,
            user_request=user_request,
            task_type=task_type,
            execution_status=ExecutionStatus.RUNNING,
        )

        config = {
            "configurable": {
                "thread_id": resolved_thread,
                "execution_id": execution.id,
                "monitor": self.monitor,
                "user_permissions": user_permissions or {"orchestration:run"},
            }
        }

        try:
            final_state = await self.graph.ainvoke(
                state_model.to_graph_state(), config=config
            )
            snapshot = await self.graph.aget_state(config)
            interrupt_payload = self._extract_interrupt(snapshot)

            if interrupt_payload is not None:
                approval = await self.approvals.create_approval_request(
                    execution_id=execution.id,
                    user_id=user_id,
                    thread_id=resolved_thread,
                    approval_type=ApprovalType(
                        interrupt_payload.get(
                            "approval_type", ApprovalType.EXTERNAL_ACTION_APPROVAL.value
                        )
                    ),
                    requested_action=interrupt_payload.get(
                        "requested_action", "Approval required"
                    ),
                    reason=interrupt_payload.get("reason", "Human review required"),
                    context_summary=interrupt_payload.get("context_summary"),
                )
                await self.monitor.update_execution_status(
                    execution.id, AgentExecutionStatus.WAITING_FOR_APPROVAL
                )
                await self.monitor.record_event(
                    execution_id=execution.id,
                    thread_id=resolved_thread,
                    event_type=AuditEventType.WORKFLOW_PAUSED,
                    agent_name=AgentName.ORCHESTRATOR.value,
                    description="Workflow paused at human approval interrupt.",
                    metadata={"approval_id": str(approval.id)},
                )
                resp = ExecutionResponse.model_validate(execution)
                resp.pending_approval = ApprovalSummary.model_validate(approval)
                return resp

            await self.monitor.update_execution_status(
                execution.id,
                AgentExecutionStatus.COMPLETED,
                result_summary=final_state.get("final_result"),
            )
            await self.monitor.record_event(
                execution_id=execution.id,
                thread_id=resolved_thread,
                event_type=AuditEventType.WORKFLOW_COMPLETED,
                agent_name=AgentName.ORCHESTRATOR.value,
                description="Workflow completed without human interrupt.",
            )
            return ExecutionResponse.model_validate(execution)

        except Exception as exc:
            await self.monitor.update_execution_status(
                execution.id,
                AgentExecutionStatus.FAILED,
                error_summary=str(exc),
            )
            await self.monitor.record_event(
                execution_id=execution.id,
                thread_id=resolved_thread,
                event_type=AuditEventType.WORKFLOW_FAILED,
                agent_name=AgentName.ORCHESTRATOR.value,
                description=f"Workflow failed: {exc}",
            )
            raise

    async def respond_and_resume(
        self,
        approval_id: UUID,
        user_id: str,
        approved: bool,
        comments: Optional[str] = None,
        user_permissions: Optional[Set[str]] = None,
    ) -> ExecutionResponse:
        """Validate approval response, persist decision, and resume checkpointed graph."""
        approval = await self.approvals.respond_to_approval(
            approval_id=approval_id,
            responding_user_id=user_id,
            approved=approved,
            comments=comments,
        )

        execution = await self.monitor.get_execution_for_user(
            approval.execution_id, user_id
        )
        if execution is None:
            raise PermissionError("Execution ownership verification failed.")

        await self.monitor.update_execution_status(
            execution.id, AgentExecutionStatus.RUNNING
        )
        await self.monitor.record_event(
            execution_id=execution.id,
            thread_id=approval.thread_id,
            event_type=AuditEventType.WORKFLOW_RESUMED,
            agent_name=AgentName.ORCHESTRATOR.value,
            description=f"Workflow resumed after approval decision (approved={approved}).",
        )

        config = {
            "configurable": {
                "thread_id": approval.thread_id,
                "execution_id": execution.id,
                "monitor": self.monitor,
                "user_permissions": user_permissions or {"orchestration:run"},
            }
        }

        try:
            final_state = await self.graph.ainvoke(
                Command(resume={"approved": approved, "comment": comments}),
                config=config,
            )
            final_status = (
                AgentExecutionStatus.COMPLETED
                if approved
                else AgentExecutionStatus.CANCELLED
            )
            await self.monitor.update_execution_status(
                execution.id,
                final_status,
                result_summary=final_state.get("final_result"),
            )
            await self.monitor.record_event(
                execution_id=execution.id,
                thread_id=approval.thread_id,
                event_type=AuditEventType.WORKFLOW_COMPLETED,
                agent_name=AgentName.ORCHESTRATOR.value,
                description=f"Workflow finished after resume (status={final_status.value}).",
            )
            return ExecutionResponse.model_validate(execution)
        except Exception as exc:
            await self.monitor.update_execution_status(
                execution.id, AgentExecutionStatus.FAILED, error_summary=str(exc)
            )
            await self.monitor.record_event(
                execution_id=execution.id,
                thread_id=approval.thread_id,
                event_type=AuditEventType.WORKFLOW_FAILED,
                agent_name=AgentName.ORCHESTRATOR.value,
                description=f"Workflow resume failed: {exc}",
            )
            raise

    async def get_workflow_status(
        self, thread_id: str, user_id: str
    ) -> Optional[WorkflowStatusResponse]:
        """Inspect latest execution and LangGraph checkpoint status for a user's thread."""
        executions = await self.monitor.list_executions_for_user(
            user_id=user_id, limit=50
        )
        match = next((e for e in executions if e.thread_id == thread_id), None)
        if match is None:
            return None

        snapshot = await self.graph.aget_state(
            {"configurable": {"thread_id": thread_id}}
        )
        next_nodes = list(getattr(snapshot, "next", ()) or ())
        has_interrupt = self._extract_interrupt(snapshot) is not None

        return WorkflowStatusResponse(
            thread_id=thread_id,
            execution_id=match.id,
            status=match.status.value,
            next_nodes=next_nodes,
            has_pending_interrupt=has_interrupt,
            final_result=match.result_summary,
        )
