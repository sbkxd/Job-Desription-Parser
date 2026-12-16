"""LangGraph workflow for Phase 4 Agentic Resume Tailoring."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel, Field

from app.agents.resume_tailoring.prompts import (
    QA_AUDITOR_SYSTEM_PROMPT,
    STRATEGIST_SYSTEM_PROMPT,
    TAILORING_PROMPT_VERSION,
    WRITER_SYSTEM_PROMPT,
    build_qa_prompt,
    build_strategist_prompt,
    build_writer_prompt,
)
from app.ai import LLMProvider
from app.models.models import ResumeFact
from app.tailoring.evidence import EvidenceValidationService
from app.tailoring.latex import (
    CompilerUnavailableError,
    compile_latex_to_pdf,
    render_latex_resume,
)
from app.tailoring.pdf_validator import validate_pdf_bytes
from app.tailoring.schemas import (
    EvidenceValidationResult,
    PDFValidationReport,
    QAReport,
    TailoredResumeContent,
    TailoringStrategyData,
)


class TailoringGraphState(BaseModel):
    """Typed state for the Resume Tailoring LangGraph workflow."""

    session_id: UUID
    user_id: str
    master_resume_id: str
    job_title: str
    job_description: str
    template_id: str = "ats_classic"
    facts_summary: str
    facts_payload: list[dict[str, Any]] = Field(default_factory=list)

    strategy: TailoringStrategyData | None = None
    strategy_approved: bool = False
    strategy_feedback: str | None = None

    tailored_content: TailoredResumeContent | None = None
    evidence_result: EvidenceValidationResult | None = None
    qa_report: QAReport | None = None
    qa_attempts: int = 0
    max_qa_attempts: int = 2

    final_approved: bool = False
    final_feedback: str | None = None

    latex_source: str | None = None
    pdf_bytes_b64: str | None = None
    pdf_validation: PDFValidationReport | None = None
    compilation_status: str = "PENDING"
    status: str = "RUNNING"
    error: str | None = None


def build_resume_tailoring_graph(  # noqa: C901
    *,
    llm_provider: LLMProvider,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
) -> Any:
    """Build and compile the Resume Tailoring LangGraph workflow."""

    async def strategist_node(state: TailoringGraphState) -> dict[str, Any]:
        strategy = await llm_provider.generate_structured(
            prompt=build_strategist_prompt(
                job_title=state.job_title,
                job_description=state.job_description,
                facts_summary=state.facts_summary,
            ),
            schema=TailoringStrategyData,
            system_prompt=STRATEGIST_SYSTEM_PROMPT,
            prompt_version=TAILORING_PROMPT_VERSION,
        )
        return {"strategy": strategy, "status": "WAITING_STRATEGY_APPROVAL"}

    def strategy_approval_node(state: TailoringGraphState) -> dict[str, Any]:
        decision = interrupt(
            {
                "approval_type": "RESUME_STRATEGY_APPROVAL",
                "session_id": str(state.session_id),
                "strategy": state.strategy.model_dump() if state.strategy else {},
            }
        )
        approved = bool(decision.get("approved", False))
        feedback = decision.get("feedback")
        return {
            "strategy_approved": approved,
            "strategy_feedback": feedback,
            "status": "WRITING" if approved else "CANCELLED",
        }

    async def writer_node(state: TailoringGraphState) -> dict[str, Any]:
        qa_feedback = None
        if state.qa_report and state.qa_report.status == "FAIL":
            qa_feedback = "; ".join(
                state.qa_report.required_corrections
                or state.qa_report.unsupported_claims
            )
        elif state.evidence_result and not state.evidence_result.passed:
            qa_feedback = "; ".join(state.evidence_result.errors)

        content = await llm_provider.generate_structured(
            prompt=build_writer_prompt(
                strategy_json=(
                    state.strategy.model_dump_json() if state.strategy else "{}"
                ),
                facts_summary=state.facts_summary,
                qa_feedback=qa_feedback,
            ),
            schema=TailoredResumeContent,
            system_prompt=WRITER_SYSTEM_PROMPT,
            prompt_version=TAILORING_PROMPT_VERSION,
        )
        return {"tailored_content": content}

    def evidence_validation_node(state: TailoringGraphState) -> dict[str, Any]:
        assert state.tailored_content is not None
        facts = [
            ResumeFact(
                id=UUID(f["id"]),
                user_id=f["user_id"],
                source_resume_id=f["source_resume_id"],
                original_text=f["original_text"],
                normalized_interpretation=f["normalized_interpretation"],
                fact_category=f["fact_category"],
                original_section=f["original_section"],
                is_user_clarification=f.get("is_user_clarification", False),
            )
            for f in state.facts_payload
        ]
        result = EvidenceValidationService.validate(
            state.tailored_content,
            facts,
            user_id=state.user_id,
            master_resume_id=state.master_resume_id,
        )
        return {"evidence_result": result}

    async def qa_auditor_node(state: TailoringGraphState) -> dict[str, Any]:
        assert state.tailored_content is not None
        report = await llm_provider.generate_structured(
            prompt=build_qa_prompt(
                resume_json=state.tailored_content.model_dump_json(),
                facts_summary=state.facts_summary,
            ),
            schema=QAReport,
            system_prompt=QA_AUDITOR_SYSTEM_PROMPT,
            prompt_version=TAILORING_PROMPT_VERSION,
        )
        # Deterministic evidence failure overrides LLM PASS
        if state.evidence_result and not state.evidence_result.passed:
            report = QAReport(
                status="FAIL",
                supported_claims=state.evidence_result.supported_claims,
                unsupported_claims=state.evidence_result.unsupported_claims,
                missing_evidence=state.evidence_result.errors,
                required_corrections=state.evidence_result.errors,
            )
        return {
            "qa_report": report,
            "qa_attempts": state.qa_attempts + 1,
        }

    def final_approval_node(state: TailoringGraphState) -> dict[str, Any]:
        decision = interrupt(
            {
                "approval_type": "RESUME_CONTENT_APPROVAL",
                "session_id": str(state.session_id),
                "qa_report": state.qa_report.model_dump() if state.qa_report else {},
            }
        )
        approved = bool(decision.get("approved", False))
        feedback = decision.get("feedback")
        return {
            "final_approved": approved,
            "final_feedback": feedback,
            "status": "GENERATING_PDF" if approved else "REJECTED",
        }

    def latex_and_pdf_node(state: TailoringGraphState) -> dict[str, Any]:
        import base64

        assert state.tailored_content is not None
        tex_source = render_latex_resume(
            state.tailored_content, template_id=state.template_id
        )
        try:
            pdf_bytes = compile_latex_to_pdf(tex_source)
            validation = validate_pdf_bytes(pdf_bytes, state.tailored_content)
            return {
                "latex_source": tex_source,
                "pdf_bytes_b64": base64.b64encode(pdf_bytes).decode("ascii"),
                "pdf_validation": validation,
                "compilation_status": (
                    "COMPILED" if validation.passed else "INVALID_PDF"
                ),
                "status": "COMPLETED" if validation.passed else "FAILED",
            }
        except CompilerUnavailableError as exc:
            return {
                "latex_source": tex_source,
                "compilation_status": "COMPILER_UNAVAILABLE",
                "status": "COMPLETED_TEX_ONLY",
                "error": str(exc),
            }
        except Exception as exc:
            return {
                "latex_source": tex_source,
                "compilation_status": "FAILED",
                "status": "FAILED",
                "error": str(exc),
            }

    def _route_after_strategy_approval(state: TailoringGraphState) -> str:
        return "writer" if state.strategy_approved else END

    def _route_after_qa(state: TailoringGraphState) -> str:
        if state.qa_report and state.qa_report.status == "PASS":
            return "final_approval"
        if state.qa_attempts < state.max_qa_attempts:
            return "writer"
        return "final_approval"

    def _route_after_final_approval(state: TailoringGraphState) -> str:
        return "latex_and_pdf" if state.final_approved else END

    graph = StateGraph(TailoringGraphState)
    graph.add_node("strategist", strategist_node)
    graph.add_node("strategy_approval", strategy_approval_node)
    graph.add_node("writer", writer_node)
    graph.add_node("evidence_validation", evidence_validation_node)
    graph.add_node("qa_auditor", qa_auditor_node)
    graph.add_node("final_approval", final_approval_node)
    graph.add_node("latex_and_pdf", latex_and_pdf_node)

    graph.add_edge(START, "strategist")
    graph.add_edge("strategist", "strategy_approval")
    graph.add_conditional_edges(
        "strategy_approval",
        _route_after_strategy_approval,
        {"writer": "writer", END: END},
    )
    graph.add_edge("writer", "evidence_validation")
    graph.add_edge("evidence_validation", "qa_auditor")
    graph.add_conditional_edges(
        "qa_auditor",
        _route_after_qa,
        {"writer": "writer", "final_approval": "final_approval"},
    )
    graph.add_conditional_edges(
        "final_approval",
        _route_after_final_approval,
        {"latex_and_pdf": "latex_and_pdf", END: END},
    )
    graph.add_edge("latex_and_pdf", END)

    return graph.compile(checkpointer=checkpointer)
