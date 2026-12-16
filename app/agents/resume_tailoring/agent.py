"""Service layer for Agentic Resume Tailoring orchestrated via LangGraph."""

from __future__ import annotations

import base64
import hashlib
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.resume_tailoring.graph import (
    TailoringGraphState,
    build_resume_tailoring_graph,
)
from app.ai import LLMProvider
from app.models.models import (
    ResumeArtifact,
    ResumeFact,
    TailoredResume,
    TailoringSession,
    TailoringStrategy,
)
from app.tailoring.schemas import (
    ApprovalDecisionRequest,
    ClarificationCreateRequest,
    ResumeFactResponse,
    StartTailoringRequest,
    TailoringSessionResponse,
)

ARTIFACTS_ROOT = Path("artifacts") / "resumes"


class TailoringNotFoundError(LookupError):
    """Raised when a tailoring session or artifact is not found for the user."""


class ResumeTailoringService:
    """Coordinates Resume Tailoring sessions, facts, HITL approvals, and artifacts."""

    def __init__(
        self,
        session: AsyncSession,
        llm_provider: LLMProvider,
        checkpointer: BaseCheckpointSaver[Any] | None = None,
    ) -> None:
        self.session = session
        self.llm_provider = llm_provider
        self.checkpointer = checkpointer or MemorySaver()

    async def ensure_facts_from_text(
        self,
        *,
        user_id: str,
        master_resume_id: str,
        resume_text: str | None,
    ) -> list[ResumeFact]:
        """Return existing facts for (user_id, master_resume_id) or extract baseline facts."""
        stmt = select(ResumeFact).where(
            ResumeFact.user_id == user_id,
            ResumeFact.source_resume_id == master_resume_id,
        )
        existing = list((await self.session.execute(stmt)).scalars().all())
        if existing or not resume_text:
            return existing

        lines = [ln.strip() for ln in resume_text.splitlines() if ln.strip()]
        created: list[ResumeFact] = []
        for idx, line in enumerate(lines[:50]):
            fact = ResumeFact(
                user_id=user_id,
                source_resume_id=master_resume_id,
                original_text=line,
                normalized_interpretation=line,
                fact_category="other",
                original_section="Master Resume",
                confidence_score=1.0,
                is_user_clarification=False,
                extraction_metadata={"line_index": idx},
            )
            self.session.add(fact)
            created.append(fact)
        await self.session.flush()
        return created

    async def add_clarification(
        self,
        *,
        user_id: str,
        master_resume_id: str,
        payload: ClarificationCreateRequest,
    ) -> ResumeFactResponse:
        """Persist a user-approved clarification as a separate immutable ResumeFact."""
        fact = ResumeFact(
            user_id=user_id,
            source_resume_id=master_resume_id,
            original_text=payload.clarification_text,
            normalized_interpretation=payload.clarification_text,
            fact_category=payload.fact_category.value,
            original_section=payload.original_section,
            confidence_score=1.0,
            is_user_clarification=True,
            parent_fact_id=payload.parent_fact_id,
        )
        self.session.add(fact)
        await self.session.flush()
        await self.session.refresh(fact)
        return ResumeFactResponse.model_validate(fact)

    async def start_session(
        self,
        *,
        user_id: str,
        payload: StartTailoringRequest,
    ) -> TailoringSessionResponse:
        """Create a TailoringSession and run Strategist until Approval A interrupt."""
        facts = await self.ensure_facts_from_text(
            user_id=user_id,
            master_resume_id=payload.master_resume_id,
            resume_text=payload.resume_text,
        )
        thread_id = f"tailor-{uuid4()}"
        ts = TailoringSession(
            user_id=user_id,
            master_resume_id=payload.master_resume_id,
            job_id=payload.job_id,
            thread_id=thread_id,
            status="RUNNING",
            current_stage="STRATEGIST",
        )
        self.session.add(ts)
        await self.session.flush()

        facts_payload = [
            {
                "id": str(f.id),
                "user_id": f.user_id,
                "source_resume_id": f.source_resume_id,
                "original_text": f.original_text,
                "normalized_interpretation": f.normalized_interpretation,
                "fact_category": f.fact_category,
                "original_section": f.original_section,
                "is_user_clarification": f.is_user_clarification,
            }
            for f in facts
        ]
        facts_summary = "\n".join(
            f"[{f.id}] ({f.fact_category}) {f.original_text}" for f in facts
        )

        graph = build_resume_tailoring_graph(
            llm_provider=self.llm_provider, checkpointer=self.checkpointer
        )
        initial_state = TailoringGraphState(
            session_id=ts.id,
            user_id=user_id,
            master_resume_id=payload.master_resume_id,
            job_title=payload.job_title or "Target Role",
            job_description=payload.job_description_text or "",
            template_id=payload.template_id,
            facts_summary=facts_summary,
            facts_payload=facts_payload,
        )
        raw = await graph.ainvoke(
            initial_state,
            config={"configurable": {"thread_id": thread_id}},
        )
        state = TailoringGraphState.model_validate(raw)

        if state.strategy is not None:
            strat = TailoringStrategy(
                tailoring_session_id=ts.id,
                version=1,
                structured_strategy=state.strategy.model_dump(),
                approval_status="PENDING",
            )
            self.session.add(strat)

        ts.status = "WAITING_STRATEGY_APPROVAL"
        ts.current_stage = "STRATEGY_APPROVAL"
        await self.session.flush()
        return await self.get_session(user_id=user_id, session_id=ts.id)

    async def approve_strategy(
        self,
        *,
        user_id: str,
        session_id: UUID,
        decision: ApprovalDecisionRequest,
    ) -> TailoringSessionResponse:
        """Resume LangGraph from Approval A -> Writer -> Evidence -> QA -> Approval B."""
        ts = await self._get_owned_session(user_id, session_id)
        graph = build_resume_tailoring_graph(
            llm_provider=self.llm_provider, checkpointer=self.checkpointer
        )
        raw = await graph.ainvoke(
            Command(
                resume={
                    "approved": decision.approved,
                    "feedback": decision.feedback,
                }
            ),
            config={"configurable": {"thread_id": ts.thread_id}},
        )
        state = TailoringGraphState.model_validate(raw)

        ts.strategy_approval_status = "APPROVED" if decision.approved else "REJECTED"
        if not decision.approved:
            ts.status = "CANCELLED"
            ts.current_stage = "CANCELLED"
            await self.session.flush()
            return await self.get_session(user_id=user_id, session_id=ts.id)

        if state.tailored_content is not None:
            tr = TailoredResume(
                user_id=user_id,
                tailoring_session_id=ts.id,
                job_id=ts.job_id,
                version=1,
                structured_content=state.tailored_content.model_dump(),
                evidence_references={
                    "claims": [
                        c.model_dump() for c in state.tailored_content.all_claims()
                    ]
                },
                qa_status=state.qa_report.status if state.qa_report else "PENDING",
                qa_report=state.qa_report.model_dump() if state.qa_report else None,
                approval_status="PENDING",
                template_id=state.template_id,
            )
            self.session.add(tr)

        ts.status = "WAITING_FINAL_APPROVAL"
        ts.current_stage = "FINAL_APPROVAL"
        await self.session.flush()
        return await self.get_session(user_id=user_id, session_id=ts.id)

    async def approve_final_resume(
        self,
        *,
        user_id: str,
        session_id: UUID,
        decision: ApprovalDecisionRequest,
    ) -> TailoringSessionResponse:
        """Resume LangGraph from Approval B -> LaTeX -> PDF -> Validation -> Artifact."""
        ts = await self._get_owned_session(user_id, session_id)
        graph = build_resume_tailoring_graph(
            llm_provider=self.llm_provider, checkpointer=self.checkpointer
        )
        raw = await graph.ainvoke(
            Command(
                resume={
                    "approved": decision.approved,
                    "feedback": decision.feedback,
                }
            ),
            config={"configurable": {"thread_id": ts.thread_id}},
        )
        state = TailoringGraphState.model_validate(raw)

        ts.final_approval_status = "APPROVED" if decision.approved else "REJECTED"
        if not decision.approved:
            ts.status = "REJECTED"
            ts.current_stage = "REJECTED"
            await self.session.flush()
            return await self.get_session(user_id=user_id, session_id=ts.id)

        tr_stmt = (
            select(TailoredResume)
            .where(TailoredResume.tailoring_session_id == ts.id)
            .order_by(TailoredResume.version.desc())
        )
        tr = (await self.session.execute(tr_stmt)).scalars().first()
        if tr is not None:
            tr.approval_status = "APPROVED"
            user_dir = ARTIFACTS_ROOT / user_id
            user_dir.mkdir(parents=True, exist_ok=True)

            if state.latex_source:
                tex_bytes = state.latex_source.encode("utf-8")
                tex_path = user_dir / f"{tr.id}.tex"
                tex_path.write_bytes(tex_bytes)
                self.session.add(
                    ResumeArtifact(
                        tailored_resume_id=tr.id,
                        artifact_type="tex",
                        storage_path=str(tex_path),
                        content_hash=hashlib.sha256(tex_bytes).hexdigest(),
                        file_size=len(tex_bytes),
                        validation_status="PASSED",
                    )
                )

            if state.pdf_bytes_b64:
                pdf_bytes = base64.b64decode(state.pdf_bytes_b64)
                pdf_path = user_dir / f"{tr.id}.pdf"
                pdf_path.write_bytes(pdf_bytes)
                val_passed = bool(state.pdf_validation and state.pdf_validation.passed)
                self.session.add(
                    ResumeArtifact(
                        tailored_resume_id=tr.id,
                        artifact_type="pdf",
                        storage_path=str(pdf_path),
                        content_hash=hashlib.sha256(pdf_bytes).hexdigest(),
                        file_size=len(pdf_bytes),
                        validation_status="PASSED" if val_passed else "FAILED",
                        validation_report=(
                            state.pdf_validation.model_dump()
                            if state.pdf_validation
                            else None
                        ),
                    )
                )

        ts.status = state.status
        ts.current_stage = "COMPLETED"
        await self.session.flush()
        return await self.get_session(user_id=user_id, session_id=ts.id)

    async def get_session(
        self, *, user_id: str, session_id: UUID
    ) -> TailoringSessionResponse:
        ts = await self._get_owned_session(user_id, session_id)
        strat = (
            (
                await self.session.execute(
                    select(TailoringStrategy)
                    .where(TailoringStrategy.tailoring_session_id == ts.id)
                    .order_by(TailoringStrategy.version.desc())
                )
            )
            .scalars()
            .first()
        )
        tr = (
            (
                await self.session.execute(
                    select(TailoredResume)
                    .where(TailoredResume.tailoring_session_id == ts.id)
                    .order_by(TailoredResume.version.desc())
                )
            )
            .scalars()
            .first()
        )
        artifacts: list[dict[str, Any]] = []
        if tr is not None:
            art_rows = (
                (
                    await self.session.execute(
                        select(ResumeArtifact).where(
                            ResumeArtifact.tailored_resume_id == tr.id
                        )
                    )
                )
                .scalars()
                .all()
            )
            artifacts = [
                {
                    "id": str(a.id),
                    "artifact_type": a.artifact_type,
                    "file_size": a.file_size,
                    "validation_status": a.validation_status,
                }
                for a in art_rows
            ]

        return TailoringSessionResponse(
            id=ts.id,
            user_id=ts.user_id,
            master_resume_id=ts.master_resume_id,
            job_id=ts.job_id,
            thread_id=ts.thread_id,
            status=ts.status,
            current_stage=ts.current_stage,
            strategy_approval_status=ts.strategy_approval_status,
            final_approval_status=ts.final_approval_status,
            created_at=ts.created_at,
            updated_at=ts.updated_at,
            strategy=strat.structured_strategy if strat else None,
            tailored_resume=tr.structured_content if tr else None,
            qa_report=tr.qa_report if tr else None,
            artifacts=artifacts,
        )

    async def list_sessions(self, *, user_id: str) -> list[TailoringSessionResponse]:
        rows = (
            (
                await self.session.execute(
                    select(TailoringSession)
                    .where(TailoringSession.user_id == user_id)
                    .order_by(TailoringSession.created_at.desc())
                )
            )
            .scalars()
            .all()
        )
        return [await self.get_session(user_id=user_id, session_id=r.id) for r in rows]

    async def _get_owned_session(
        self, user_id: str, session_id: UUID
    ) -> TailoringSession:
        ts = (
            await self.session.execute(
                select(TailoringSession).where(
                    TailoringSession.id == session_id,
                    TailoringSession.user_id == user_id,
                )
            )
        ).scalar_one_or_none()
        if ts is None:
            raise TailoringNotFoundError(
                f"TailoringSession {session_id} not found for user."
            )
        return ts
