"""LangGraph subgraph for the Job Application Manager Agent."""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph

from app.agents.application_manager.prompts import (
    APPLICATION_MANAGER_PROMPT_VERSION,
    INTENT_SYSTEM_PROMPT,
    build_intent_prompt,
)
from app.agents.application_manager.schemas import (
    ApplicationIntent,
    ApplicationManagerState,
    IntentClassificationResult,
)
from app.ai import LLMProvider
from app.applications.lifecycle import InvalidStatusTransitionError
from app.models.models import ApplicationStatus
from app.orchestration.tools.registry import CentralToolRegistry

_WRITE_INTENTS = {
    ApplicationIntent.CONFIRM_APPLIED,
    ApplicationIntent.UPDATE_APPLICATION_STATUS,
    ApplicationIntent.ADD_APPLICATION_NOTE,
    ApplicationIntent.SET_NEXT_ACTION,
}

_PORTFOLIO_INTENTS = {
    ApplicationIntent.LIST_APPLICATIONS,
    ApplicationIntent.FILTER_APPLICATIONS,
    ApplicationIntent.GET_APPLICATION_SUMMARY,
    ApplicationIntent.GET_PENDING_RESPONSES,
    ApplicationIntent.GET_NOT_APPLIED_JOBS,
    ApplicationIntent.GET_INTERVIEWS,
    ApplicationIntent.GET_OFFERS,
    ApplicationIntent.EXPORT_APPLICATION_TRACKER,
}


def build_application_manager_graph(  # noqa: C901
    *,
    llm_provider: LLMProvider,
    registry: CentralToolRegistry,
    user_permissions: set[str],
) -> Any:
    """Build and compile the Job Application Manager LangGraph subgraph."""

    async def intent_analysis_node(
        state: ApplicationManagerState,
    ) -> dict[str, Any]:
        intent_res = await llm_provider.generate_structured(
            prompt=build_intent_prompt(state.user_message, state.today_iso),
            schema=IntentClassificationResult,
            system_prompt=INTENT_SYSTEM_PROMPT,
            prompt_version=APPLICATION_MANAGER_PROMPT_VERSION,
        )
        if intent_res.intent == ApplicationIntent.CLARIFY_REQUEST:
            return {
                "intent_result": intent_res,
                "clarification_needed": True,
                "status": "WAITING_FOR_INPUT",
                "reply": intent_res.clarification_question
                or "Could you clarify which job application or action you mean?",
            }
        return {"intent_result": intent_res}

    async def entity_resolution_node(
        state: ApplicationManagerState,
    ) -> dict[str, Any]:
        intent_res = state.intent_result
        assert intent_res is not None

        if intent_res.intent in _PORTFOLIO_INTENTS:
            return {}

        if state.application_id is not None:
            out = (
                await registry.execute(
                    "get_application",
                    {
                        "user_id": state.user_id,
                        "application_id": str(state.application_id),
                    },
                    user_permissions=user_permissions,
                )
            ).summary
            return {
                "matched_applications": [out["application"]],
                "selected_application": out["application"],
            }

        if intent_res.intent == ApplicationIntent.REGISTER_JOB:
            return {}

        if intent_res.company_name or intent_res.job_title:
            out = (
                await registry.execute(
                    "search_tracked_jobs",
                    {
                        "user_id": state.user_id,
                        "company": intent_res.company_name,
                        "job_title": intent_res.job_title,
                    },
                    user_permissions=user_permissions,
                )
            ).summary
            matches = out["applications"]
            if len(matches) == 1:
                return {
                    "matched_applications": matches,
                    "selected_application": matches[0],
                }
            if len(matches) > 1:
                options = ", ".join(
                    f"{m.company_name} - {m.job_title}" for m in matches[:5]
                )
                return {
                    "matched_applications": matches,
                    "clarification_needed": True,
                    "status": "WAITING_FOR_INPUT",
                    "reply": (
                        f"I found multiple matching applications ({options}). "
                        "Which one would you like to update?"
                    ),
                }
            return {
                "matched_applications": [],
                "clarification_needed": True,
                "status": "WAITING_FOR_INPUT",
                "reply": (
                    "I could not find a matching application in your tracker. "
                    "Please provide the company name and role, or register the job first."
                ),
            }

        return {
            "clarification_needed": True,
            "status": "WAITING_FOR_INPUT",
            "reply": "Which company or job application are you referring to?",
        }

    async def tool_execution_node(  # noqa: C901
        state: ApplicationManagerState,
    ) -> dict[str, Any]:
        intent_res = state.intent_result
        assert intent_res is not None
        intent = intent_res.intent

        try:
            if intent == ApplicationIntent.REGISTER_JOB:
                if not intent_res.company_name or not intent_res.job_title:
                    return {
                        "clarification_needed": True,
                        "status": "WAITING_FOR_INPUT",
                        "reply": "Please provide both the company name and job title to register this job.",
                    }
                out = (
                    await registry.execute(
                        "register_job_opportunity",
                        {
                            "user_id": state.user_id,
                            "company_name": intent_res.company_name,
                            "job_title": intent_res.job_title,
                            "job_location": intent_res.job_location,
                            "job_url": intent_res.job_url,
                        },
                        user_permissions=user_permissions,
                    )
                ).summary
                return {
                    "selected_tool": "register_job_opportunity",
                    "tool_output": out,
                    "selected_application": out["application"],
                }

            if intent in {
                ApplicationIntent.CONFIRM_APPLIED,
                ApplicationIntent.UPDATE_APPLICATION_STATUS,
            }:
                assert state.selected_application is not None
                target_status = intent_res.target_status or (
                    ApplicationStatus.APPLIED
                    if intent == ApplicationIntent.CONFIRM_APPLIED
                    else None
                )
                if target_status is None:
                    return {
                        "clarification_needed": True,
                        "status": "WAITING_FOR_INPUT",
                        "reply": "What status would you like to set for this application?",
                    }
                notes = intent_res.note_text
                if (
                    target_status == ApplicationStatus.INTERVIEW
                    and intent_res.date_reference
                    and not notes
                ):
                    notes = f"Interview mentioned for {intent_res.date_reference}"
                out = (
                    await registry.execute(
                        "update_application_status",
                        {
                            "user_id": state.user_id,
                            "application_id": str(state.selected_application.id),
                            "new_status": target_status.value,
                            "application_date": (
                                intent_res.resolved_iso_date.isoformat()
                                if intent_res.resolved_iso_date
                                and target_status == ApplicationStatus.APPLIED
                                else None
                            ),
                            "notes": notes,
                            "related_execution_id": str(state.execution_id),
                        },
                        user_permissions=user_permissions,
                    )
                ).summary
                return {
                    "selected_tool": "update_application_status",
                    "tool_output": out,
                    "selected_application": out["application"],
                }

            if intent == ApplicationIntent.ADD_APPLICATION_NOTE:
                assert state.selected_application is not None
                out = (
                    await registry.execute(
                        "add_application_note",
                        {
                            "user_id": state.user_id,
                            "application_id": str(state.selected_application.id),
                            "notes": intent_res.note_text or state.user_message,
                        },
                        user_permissions=user_permissions,
                    )
                ).summary
                return {
                    "selected_tool": "add_application_note",
                    "tool_output": out,
                    "selected_application": out["application"],
                }

            if intent == ApplicationIntent.SET_NEXT_ACTION:
                assert state.selected_application is not None
                out = (
                    await registry.execute(
                        "set_application_next_action",
                        {
                            "user_id": state.user_id,
                            "application_id": str(state.selected_application.id),
                            "next_action": intent_res.next_action or state.user_message,
                            "next_action_date": (
                                intent_res.resolved_iso_date.isoformat()
                                if intent_res.resolved_iso_date
                                else None
                            ),
                        },
                        user_permissions=user_permissions,
                    )
                ).summary
                return {
                    "selected_tool": "set_application_next_action",
                    "tool_output": out,
                    "selected_application": out["application"],
                }

            if intent == ApplicationIntent.GET_APPLICATION_DETAILS:
                assert state.selected_application is not None
                return {
                    "selected_tool": "get_application",
                    "tool_output": {"application": state.selected_application},
                }

            if intent == ApplicationIntent.GET_APPLICATION_SUMMARY:
                out = (
                    await registry.execute(
                        "get_application_summary",
                        {"user_id": state.user_id},
                        user_permissions=user_permissions,
                    )
                ).summary
                return {
                    "selected_tool": "get_application_summary",
                    "tool_output": out,
                    "summary": out["summary"],
                }

            if intent == ApplicationIntent.GET_PENDING_RESPONSES:
                out = (
                    await registry.execute(
                        "list_applications",
                        {"user_id": state.user_id, "pending_only": True},
                        user_permissions=user_permissions,
                    )
                ).summary
                return {
                    "selected_tool": "list_applications",
                    "tool_output": out,
                    "matched_applications": out["applications"],
                }

            if intent == ApplicationIntent.GET_NOT_APPLIED_JOBS:
                out = (
                    await registry.execute(
                        "list_applications",
                        {"user_id": state.user_id, "not_applied_only": True},
                        user_permissions=user_permissions,
                    )
                ).summary
                return {
                    "selected_tool": "list_applications",
                    "tool_output": out,
                    "matched_applications": out["applications"],
                }

            if intent == ApplicationIntent.GET_INTERVIEWS:
                out = (
                    await registry.execute(
                        "list_applications",
                        {
                            "user_id": state.user_id,
                            "status": ApplicationStatus.INTERVIEW.value,
                        },
                        user_permissions=user_permissions,
                    )
                ).summary
                return {
                    "selected_tool": "list_applications",
                    "tool_output": out,
                    "matched_applications": out["applications"],
                }

            if intent == ApplicationIntent.GET_OFFERS:
                out = (
                    await registry.execute(
                        "list_applications",
                        {
                            "user_id": state.user_id,
                            "status": ApplicationStatus.OFFER.value,
                        },
                        user_permissions=user_permissions,
                    )
                ).summary
                return {
                    "selected_tool": "list_applications",
                    "tool_output": out,
                    "matched_applications": out["applications"],
                }

            if intent == ApplicationIntent.EXPORT_APPLICATION_TRACKER:
                fmt = intent_res.export_format or "csv"
                tool_name = (
                    "export_application_tracker_xlsx"
                    if fmt == "xlsx"
                    else "export_application_tracker_csv"
                )
                out = (
                    await registry.execute(
                        tool_name,
                        {"user_id": state.user_id, "format": fmt},
                        user_permissions=user_permissions,
                    )
                ).summary
                return {
                    "selected_tool": tool_name,
                    "tool_output": out,
                }

            # Default: LIST_APPLICATIONS / FILTER_APPLICATIONS
            out = (
                await registry.execute(
                    "list_applications",
                    {
                        "user_id": state.user_id,
                        "status": (
                            intent_res.target_status.value
                            if intent_res.target_status
                            else None
                        ),
                        "company": intent_res.company_name,
                        "job_title": intent_res.job_title,
                        "location": intent_res.job_location,
                    },
                    user_permissions=user_permissions,
                )
            ).summary
            return {
                "selected_tool": "list_applications",
                "tool_output": out,
                "matched_applications": out["applications"],
            }
        except InvalidStatusTransitionError as exc:
            return {
                "error": str(exc),
                "status": "FAILED",
                "reply": str(exc),
            }
        except Exception as exc:
            return {
                "error": str(exc),
                "status": "FAILED",
                "reply": f"Unable to complete the request: {exc}",
            }

    async def result_verification_node(
        state: ApplicationManagerState,
    ) -> dict[str, Any]:
        if state.error:
            return {"verified": False}
        intent_res = state.intent_result
        assert intent_res is not None
        if intent_res.intent in _WRITE_INTENTS and state.selected_application:
            out = (
                await registry.execute(
                    "get_application",
                    {
                        "user_id": state.user_id,
                        "application_id": str(state.selected_application.id),
                    },
                    user_permissions=user_permissions,
                )
            ).summary
            return {
                "selected_application": out["application"],
                "verified": True,
            }
        return {"verified": True}

    async def response_node(state: ApplicationManagerState) -> dict[str, Any]:
        if state.reply:
            return {}
        intent_res = state.intent_result
        assert intent_res is not None
        intent = intent_res.intent

        if state.selected_application and intent in _WRITE_INTENTS | {
            ApplicationIntent.REGISTER_JOB,
            ApplicationIntent.GET_APPLICATION_DETAILS,
        }:
            app = state.selected_application
            return {
                "status": "COMPLETED",
                "reply": (
                    f"{app.company_name} — {app.job_title} is now in status "
                    f"'{app.application_status.value}'."
                ),
            }

        if state.summary is not None:
            s = state.summary
            return {
                "status": "COMPLETED",
                "reply": (
                    f"You are tracking {s.total_opportunities} opportunities: "
                    f"{s.applied} applied, {s.interview} interviews, "
                    f"{s.offer} offers, {s.pending_responses} awaiting response."
                ),
            }

        if intent == ApplicationIntent.EXPORT_APPLICATION_TRACKER:
            return {
                "status": "COMPLETED",
                "reply": (
                    f"Exported {state.tool_output.get('row_count', 0)} applications "
                    f"to {state.tool_output.get('filename', 'tracker')}."
                ),
            }

        count = len(state.matched_applications)
        return {
            "status": "COMPLETED",
            "reply": f"Found {count} matching application(s).",
        }

    def _route_after_intent(state: ApplicationManagerState) -> str:
        if state.clarification_needed:
            return "response"
        return "entity_resolution"

    def _route_after_entity(state: ApplicationManagerState) -> str:
        if state.clarification_needed:
            return "response"
        return "tool_execution"

    def _route_after_tool(state: ApplicationManagerState) -> str:
        if state.clarification_needed or state.error:
            return "response"
        return "result_verification"

    graph = StateGraph(ApplicationManagerState)
    graph.add_node("intent_analysis", intent_analysis_node)
    graph.add_node("entity_resolution", entity_resolution_node)
    graph.add_node("tool_execution", tool_execution_node)
    graph.add_node("result_verification", result_verification_node)
    graph.add_node("response", response_node)

    graph.add_edge(START, "intent_analysis")
    graph.add_conditional_edges(
        "intent_analysis",
        _route_after_intent,
        {"entity_resolution": "entity_resolution", "response": "response"},
    )
    graph.add_conditional_edges(
        "entity_resolution",
        _route_after_entity,
        {"tool_execution": "tool_execution", "response": "response"},
    )
    graph.add_conditional_edges(
        "tool_execution",
        _route_after_tool,
        {"result_verification": "result_verification", "response": "response"},
    )
    graph.add_edge("result_verification", "response")
    graph.add_edge("response", END)

    return graph.compile()
