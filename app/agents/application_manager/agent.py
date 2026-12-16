"""Job Application Manager Agent service integrated with Landr orchestration."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.application_manager.graph import build_application_manager_graph
from app.agents.application_manager.schemas import (
    ApplicationIntent,
    ApplicationManagerState,
)
from app.agents.application_manager.tools import register_application_manager_tools
from app.ai import LLMProvider
from app.applications.schemas import NaturalLanguageAgentResponse
from app.models.models import AgentExecutionStatus
from app.orchestration.monitoring.monitor import (
    AuditEventType,
    ExecutionMonitorService,
)
from app.orchestration.tools.registry import CentralToolRegistry


class ApplicationManagerAgent:
    """Executes natural-language application management requests via LangGraph."""

    def __init__(
        self,
        session: AsyncSession,
        llm_provider: LLMProvider,
        registry: CentralToolRegistry | None = None,
    ) -> None:
        self.session = session
        self.llm_provider = llm_provider
        self.registry = registry or CentralToolRegistry()
        register_application_manager_tools(self.registry, session)
        self.monitor = ExecutionMonitorService(session)

    async def handle_message(
        self,
        *,
        user_id: str,
        user_permissions: set[str],
        message: str,
        thread_id: str | None = None,
        application_id: UUID | None = None,
    ) -> NaturalLanguageAgentResponse:
        """Run the Application Manager subgraph and record execution audit events."""
        effective_thread_id = thread_id or str(uuid4())
        execution = await self.monitor.create_execution(
            user_id=user_id,
            thread_id=effective_thread_id,
            agent_name="application_manager",
            task_type="application_management",
            input_summary=message[:300],
            model_identifier=getattr(self.llm_provider, "model_name", "gemini"),
        )
        exec_id = execution.id or uuid4()
        await self.monitor.record_event(
            execution_id=exec_id,
            thread_id=effective_thread_id,
            event_type=AuditEventType.AGENT_STARTED,
            agent_name="application_manager",
            description="Started Job Application Manager Agent",
        )

        graph = build_application_manager_graph(
            llm_provider=self.llm_provider,
            registry=self.registry,
            user_permissions=user_permissions,
        )
        initial_state = ApplicationManagerState(
            execution_id=exec_id,
            thread_id=effective_thread_id,
            user_id=user_id,
            user_message=message,
            application_id=application_id,
            today_iso=datetime.now(timezone.utc).date().isoformat(),
        )

        raw_result = await graph.ainvoke(initial_state)
        final_state = ApplicationManagerState.model_validate(raw_result)

        exec_status = AgentExecutionStatus.COMPLETED
        if final_state.clarification_needed:
            exec_status = AgentExecutionStatus.WAITING_FOR_INPUT
        elif final_state.error:
            exec_status = AgentExecutionStatus.FAILED

        await self.monitor.update_execution_status(
            execution_id=exec_id,
            status=exec_status,
            error_summary=final_state.error,
            result_summary=final_state.reply[:300],
        )
        await self.monitor.record_event(
            execution_id=exec_id,
            thread_id=effective_thread_id,
            event_type=(
                AuditEventType.CLARIFICATION_REQUESTED
                if final_state.clarification_needed
                else AuditEventType.AGENT_COMPLETED
            ),
            agent_name="application_manager",
            description=final_state.reply[:300],
            metadata={
                "intent": (
                    final_state.intent_result.intent.value
                    if final_state.intent_result
                    else ApplicationIntent.CLARIFY_REQUEST.value
                ),
                "tool": final_state.selected_tool,
                "verified": final_state.verified,
            },
        )

        intent_name = (
            final_state.intent_result.intent.value
            if final_state.intent_result
            else ApplicationIntent.CLARIFY_REQUEST.value
        )
        return NaturalLanguageAgentResponse(
            execution_id=exec_id,
            thread_id=effective_thread_id,
            intent=intent_name,
            status=final_state.status,
            reply=final_state.reply,
            clarification_needed=final_state.clarification_needed,
            approval_required=final_state.approval_required,
            approval_id=final_state.approval_id,
            tool_used=final_state.selected_tool,
            verified=final_state.verified,
            application=final_state.selected_application,
            applications=final_state.matched_applications or None,
            summary=final_state.summary,
        )
