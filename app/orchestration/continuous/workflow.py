"""Continuous 9-stage end-to-end Landr workflow backed by PostgreSQL & LangGraph."""

from __future__ import annotations

import re
from typing import Any
from uuid import UUID, uuid4

import fitz
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.resume_tailoring.agent import ResumeTailoringService
from app.ai import LLMProvider
from app.applications.intake import intake_job_application
from app.applications.schemas import ApplicationStatusUpdateRequest
from app.applications.service import ApplicationService
from app.models.models import AgentExecutionStatus, ApplicationStatus
from app.orchestration.monitoring.monitor import AuditEventType, ExecutionMonitorService
from app.tailoring.schemas import ApprovalDecisionRequest, StartTailoringRequest


class ContinuousWorkflowResponse(BaseModel):
    """Unified state returned to the frontend for the continuous 9-stage pipeline."""

    thread_id: str
    execution_id: UUID
    current_stage: str
    status: str
    awaiting_action: str | None = None
    master_resume_id: str
    resume_char_count: int = 0
    facts_count: int = 0
    job_title: str
    company_name: str
    compatibility_score: float = 0.0
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    application_id: UUID | None = None
    application_status: str | None = None
    tailoring_session_id: UUID | None = None
    strategy: dict[str, Any] | None = None
    tailored_resume: dict[str, Any] | None = None
    qa_report: dict[str, Any] | None = None
    artifacts: list[dict[str, Any]] = Field(default_factory=list)
    error: str | None = None


def extract_pdf_text(pdf_bytes: bytes) -> str:
    """Extract plain text from an uploaded resume PDF using PyMuPDF."""
    if not pdf_bytes:
        raise ValueError("Uploaded PDF file is empty.")
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        pages = [page.get_text("text").strip() for page in doc]
        text = "\n".join(p for p in pages if p)
        if not text:
            raise ValueError("Could not extract any text from the uploaded PDF.")
        return text
    finally:
        doc.close()


def compute_basic_compatibility(
    resume_text: str, jd_text: str
) -> tuple[float, list[str], list[str]]:
    """Deterministic keyword/skill overlap between resume and JD."""
    jd_tokens = {
        t.lower()
        for t in re.findall(r"[A-Za-z][A-Za-z0-9+#.-]{1,24}", jd_text)
        if len(t) >= 3
    }
    res_lower = resume_text.lower()
    common_tech = {
        "python",
        "fastapi",
        "postgresql",
        "sql",
        "react",
        "nextjs",
        "typescript",
        "docker",
        "aws",
        "git",
        "langchain",
        "langgraph",
        "gemini",
        "alembic",
        "sqlalchemy",
    }
    jd_skills = sorted(jd_tokens & common_tech)
    if not jd_skills:
        return 0.0, [], []
    matched = [s for s in jd_skills if s in res_lower]
    missing = [s for s in jd_skills if s not in res_lower]
    score = round((len(matched) / len(jd_skills)) * 100.0, 1)
    return score, matched, missing


class ContinuousWorkflowService:
    """Orchestrates the single continuous Landr workflow across all 9 stages."""

    def __init__(
        self,
        session: AsyncSession,
        llm_provider: LLMProvider,
        checkpointer: BaseCheckpointSaver[Any] | None = None,
    ) -> None:
        self.session = session
        self.llm_provider = llm_provider
        self.checkpointer = checkpointer or MemorySaver()
        self.monitor = ExecutionMonitorService(session)
        self.tailoring = ResumeTailoringService(
            session=session,
            llm_provider=llm_provider,
            checkpointer=self.checkpointer,
        )
        self.app_service = ApplicationService(session)

    async def start(
        self,
        *,
        user_id: str,
        resume_pdf_bytes: bytes,
        job_description: str,
        job_title: str,
        company_name: str,
        job_url: str | None = None,
        template_id: str = "ats_classic",
    ) -> ContinuousWorkflowResponse:
        """Stages 1–4: Parse resume PDF, compute compatibility, and intake application."""
        thread_id = f"landr-{uuid4()}"
        master_resume_id = f"resume-{uuid4().hex[:12]}"

        resume_text = extract_pdf_text(resume_pdf_bytes)
        facts = await self.tailoring.ensure_facts_from_text(
            user_id=user_id,
            master_resume_id=master_resume_id,
            resume_text=resume_text,
        )

        score, matched, missing = compute_basic_compatibility(
            resume_text, job_description
        )

        intake = await intake_job_application(
            self.session,
            user_id=user_id,
            job_id=None,
            company_name=company_name,
            job_title=job_title,
            job_url=job_url,
            source="continuous_pipeline",
            actor=user_id,
        )

        execution = await self.monitor.create_execution(
            user_id=user_id,
            thread_id=thread_id,
            agent_name="landr_continuous_orchestrator",
            task_type="continuous_workflow",
            input_summary=f"{company_name} - {job_title}",
        )
        exec_id = execution.id or uuid4()
        await self.monitor.record_event(
            execution_id=exec_id,
            thread_id=thread_id,
            event_type=AuditEventType.WORKFLOW_STARTED,
            agent_name="landr_continuous_orchestrator",
            description="Started continuous 9-stage workflow",
            metadata={
                "master_resume_id": master_resume_id,
                "application_id": str(intake.application.id),
                "compatibility_score": score,
            },
        )

        return ContinuousWorkflowResponse(
            thread_id=thread_id,
            execution_id=exec_id,
            current_stage="APPLICATION_CONTEXT",
            status="AWAITING_APPLICATION_CONFIRMATION",
            awaiting_action="APPLICATION_CONFIRMATION",
            master_resume_id=master_resume_id,
            resume_char_count=len(resume_text),
            facts_count=len(facts),
            job_title=job_title,
            company_name=company_name,
            compatibility_score=score,
            matched_skills=matched,
            missing_skills=missing,
            application_id=intake.application.id,
            application_status=intake.application.application_status.value,
        )

    async def confirm_application_and_start_tailoring(
        self,
        *,
        user_id: str,
        thread_id: str,
        execution_id: UUID,
        application_id: UUID,
        master_resume_id: str,
        job_title: str,
        company_name: str,
        job_description: str,
        application_status: ApplicationStatus,
        template_id: str = "ats_classic",
    ) -> ContinuousWorkflowResponse:
        """Stage 4 -> Stage 5: Update application status and run Tailoring Strategist."""
        app = await self.app_service.update_status(
            user_id,
            application_id,
            ApplicationStatusUpdateRequest(
                new_status=application_status,
                notes="Confirmed in continuous Landr workflow",
            ),
            actor=user_id,
            update_source="continuous_workflow",
            related_execution_id=execution_id,
        )

        ts = await self.tailoring.start_session(
            user_id=user_id,
            payload=StartTailoringRequest(
                master_resume_id=master_resume_id,
                job_title=job_title,
                company_name=company_name,
                job_description_text=job_description,
                template_id=template_id,
            ),
        )

        return ContinuousWorkflowResponse(
            thread_id=thread_id,
            execution_id=execution_id,
            current_stage="STRATEGY_APPROVAL",
            status="WAITING_STRATEGY_APPROVAL",
            awaiting_action="STRATEGY_APPROVAL",
            master_resume_id=master_resume_id,
            job_title=job_title,
            company_name=company_name,
            application_id=app.id,
            application_status=app.application_status.value,
            tailoring_session_id=ts.id,
            strategy=ts.strategy,
        )

    async def approve_strategy(
        self,
        *,
        user_id: str,
        thread_id: str,
        execution_id: UUID,
        tailoring_session_id: UUID,
        approved: bool,
        feedback: str | None = None,
    ) -> ContinuousWorkflowResponse:
        """Stage 5 -> Stages 6–7: Approve strategy, run Writer + Evidence + QA."""
        ts = await self.tailoring.approve_strategy(
            user_id=user_id,
            session_id=tailoring_session_id,
            decision=ApprovalDecisionRequest(approved=approved, feedback=feedback),
        )
        return ContinuousWorkflowResponse(
            thread_id=thread_id,
            execution_id=execution_id,
            current_stage="FINAL_APPROVAL" if approved else "CANCELLED",
            status=ts.status,
            awaiting_action="FINAL_APPROVAL" if approved else None,
            master_resume_id=ts.master_resume_id,
            job_title="",
            company_name="",
            tailoring_session_id=ts.id,
            strategy=ts.strategy,
            tailored_resume=ts.tailored_resume,
            qa_report=ts.qa_report,
        )

    async def approve_final(
        self,
        *,
        user_id: str,
        thread_id: str,
        execution_id: UUID,
        tailoring_session_id: UUID,
        approved: bool,
        feedback: str | None = None,
    ) -> ContinuousWorkflowResponse:
        """Stage 8–9: Final approval -> LaTeX -> Tectonic PDF -> PyMuPDF Validation."""
        ts = await self.tailoring.approve_final_resume(
            user_id=user_id,
            session_id=tailoring_session_id,
            decision=ApprovalDecisionRequest(approved=approved, feedback=feedback),
        )
        await self.monitor.update_execution_status(
            execution_id=execution_id,
            status=(
                AgentExecutionStatus.COMPLETED
                if approved
                else AgentExecutionStatus.CANCELLED
            ),
            result_summary=f"Continuous workflow finished with status {ts.status}",
        )
        return ContinuousWorkflowResponse(
            thread_id=thread_id,
            execution_id=execution_id,
            current_stage="COMPLETED" if approved else "REJECTED",
            status=ts.status,
            awaiting_action=None,
            master_resume_id=ts.master_resume_id,
            job_title="",
            company_name="",
            tailoring_session_id=ts.id,
            strategy=ts.strategy,
            tailored_resume=ts.tailored_resume,
            qa_report=ts.qa_report,
            artifacts=ts.artifacts,
        )
