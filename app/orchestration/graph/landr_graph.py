"""Central Landr Orchestrator LangGraph definition and infrastructure demo workflow."""

from typing import Any, Dict, Literal, Optional
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel, Field

from app.ai import LLMProvider
from app.orchestration.monitoring.monitor import AuditEventType, ExecutionMonitorService
from app.orchestration.state.landr_state import (
    AgentDecisionRecord,
    AgentName,
    ApprovalStatus,
    ApprovalType,
    ExecutionStatus,
    LandrState,
    TaskType,
)
from app.orchestration.tools.registry import CentralToolRegistry


class _RouteClassification(BaseModel):
    """Structured route decision when optional Gemini classification is used."""

    task_type: Literal["infrastructure_demo", "general"] = Field(
        default="infrastructure_demo"
    )
    reason: str = Field(..., description="Short explanation of the routing decision.")


async def _classify_route(
    state: LandrState, llm_provider: Optional[LLMProvider]
) -> tuple[str, str]:
    requested_task = state.get("task_type") or TaskType.INFRASTRUCTURE_DEMO.value
    reason = f"Deterministic route selected for task_type='{requested_task}'."

    if (
        requested_task == TaskType.GENERAL.value
        and llm_provider is not None
        and state.get("user_request")
    ):
        try:
            route = await llm_provider.generate_structured(
                prompt=f"Classify this Landr request: {state['user_request']}",
                schema=_RouteClassification,
                system_prompt=(
                    "Classify the request into 'infrastructure_demo' or 'general'. "
                    "Return JSON only."
                ),
                prompt_version="landr_route_v1",
            )
            return route.task_type, route.reason
        except Exception as exc:
            reason = f"LLM routing fallback to deterministic route: {exc}"
    return requested_task, reason


def build_landr_orchestrator_graph(
    tool_registry: CentralToolRegistry,
    checkpointer: Optional[BaseCheckpointSaver[Any]] = None,
    llm_provider: Optional[LLMProvider] = None,
) -> Any:
    """Build and compile the central Landr Orchestrator StateGraph."""

    async def orchestrator_route_node(
        state: LandrState, config: RunnableConfig
    ) -> Dict[str, Any]:
        cfg = config.get("configurable", {})
        monitor: Optional[ExecutionMonitorService] = cfg.get("monitor")
        execution_id: Optional[UUID] = cfg.get("execution_id")
        thread_id = state.get("thread_id", "")

        requested_task, reason = await _classify_route(state, llm_provider)

        decision = AgentDecisionRecord(
            agent=AgentName.ORCHESTRATOR.value,
            decision=f"route_to:{AgentName.INFRA_DEMO.value}",
            reason=reason,
            target_route="demo_worker",
        )

        if monitor is not None and execution_id is not None:
            await monitor.record_event(
                execution_id=execution_id,
                thread_id=thread_id,
                event_type=AuditEventType.DECISION_RECORDED,
                agent_name=AgentName.ORCHESTRATOR.value,
                description=f"Routed workflow to demo_worker ({requested_task})",
                metadata={"target_route": "demo_worker", "task_type": requested_task},
            )

        return {
            "task_type": requested_task,
            "current_agent": AgentName.INFRA_DEMO.value,
            "execution_status": ExecutionStatus.RUNNING.value,
            "agent_decisions": [decision.model_dump(mode="json")],
        }

    async def demo_worker_node(
        state: LandrState, config: RunnableConfig
    ) -> Dict[str, Any]:
        cfg = config.get("configurable", {})
        monitor: Optional[ExecutionMonitorService] = cfg.get("monitor")
        execution_id: Optional[UUID] = cfg.get("execution_id")
        user_perms = cfg.get("user_permissions") or {"orchestration:run"}
        thread_id = state.get("thread_id", "")

        echo_res = await tool_registry.execute(
            name="echo_diagnostic",
            arguments={"objective": state.get("user_request", "demo")},
            user_permissions=user_perms,
            execution_id=execution_id,
            thread_id=thread_id,
            monitor=monitor,
        )
        readiness_res = await tool_registry.execute(
            name="sample_readiness_check",
            arguments={"target_action": "controlled_sample_action"},
            user_permissions=user_perms,
            execution_id=execution_id,
            thread_id=thread_id,
            monitor=monitor,
        )

        return {
            "tool_results": [
                echo_res.model_dump(mode="json"),
                readiness_res.model_dump(mode="json"),
            ],
            "execution_metadata": {
                "demo_worker_completed": True,
                "tools_invoked": ["echo_diagnostic", "sample_readiness_check"],
            },
        }

    async def approval_gate_node(
        state: LandrState, config: RunnableConfig
    ) -> Dict[str, Any]:
        thread_id = state.get("thread_id", "")
        run_id = state.get("run_id", "")

        interrupt_payload = {
            "approval_type": ApprovalType.EXTERNAL_ACTION_APPROVAL.value,
            "requested_action": "Execute harmless controlled sample completion",
            "reason": "Infrastructure verification requires explicit human approval.",
            "thread_id": thread_id,
            "run_id": run_id,
            "context_summary": {
                "task_type": state.get("task_type"),
                "tools_invoked": state.get("execution_metadata", {}).get(
                    "tools_invoked", []
                ),
            },
        }

        # Pause workflow via official LangGraph interrupt()
        human_response = interrupt(interrupt_payload)
        approved = bool(
            isinstance(human_response, dict) and human_response.get("approved", False)
        )
        comment = (
            human_response.get("comment") if isinstance(human_response, dict) else None
        )

        status_val = (
            ApprovalStatus.APPROVED.value if approved else ApprovalStatus.REJECTED.value
        )
        return {
            "approval_status": status_val,
            "approval_comment": comment,
        }

    def route_after_approval(
        state: LandrState,
    ) -> Literal["complete_action", "reject_action"]:
        if state.get("approval_status") == ApprovalStatus.APPROVED.value:
            return "complete_action"
        return "reject_action"

    async def complete_action_node(
        state: LandrState, config: RunnableConfig
    ) -> Dict[str, Any]:
        return {
            "execution_status": ExecutionStatus.COMPLETED.value,
            "final_result": {
                "outcome": "approved_and_completed",
                "thread_id": state.get("thread_id"),
                "run_id": state.get("run_id"),
                "tools_executed": len(state.get("tool_results") or []),
                "comment": state.get("approval_comment"),
            },
        }

    async def reject_action_node(
        state: LandrState, config: RunnableConfig
    ) -> Dict[str, Any]:
        return {
            "execution_status": ExecutionStatus.CANCELLED.value,
            "final_result": {
                "outcome": "rejected_by_human",
                "thread_id": state.get("thread_id"),
                "run_id": state.get("run_id"),
                "comment": state.get("approval_comment"),
            },
        }

    builder = StateGraph(LandrState)
    builder.add_node("orchestrator_route", orchestrator_route_node)
    builder.add_node("demo_worker", demo_worker_node)
    builder.add_node("approval_gate", approval_gate_node)
    builder.add_node("complete_action", complete_action_node)
    builder.add_node("reject_action", reject_action_node)

    builder.set_entry_point("orchestrator_route")
    builder.add_edge("orchestrator_route", "demo_worker")
    builder.add_edge("demo_worker", "approval_gate")
    builder.add_conditional_edges(
        "approval_gate",
        route_after_approval,
        {
            "complete_action": "complete_action",
            "reject_action": "reject_action",
        },
    )
    builder.add_edge("complete_action", END)
    builder.add_edge("reject_action", END)

    return builder.compile(checkpointer=checkpointer)
