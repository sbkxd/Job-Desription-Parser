"""Authenticated FastAPI endpoints for Phase 4 Agentic Resume Tailoring."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.resume_tailoring.agent import (
    ResumeTailoringService,
    TailoringNotFoundError,
)
from app.ai import get_llm_provider
from app.api.dependencies.auth import AuthenticatedUser, get_current_user
from app.database.session import get_db_session
from app.models.models import ResumeArtifact, TailoredResume
from app.tailoring.schemas import (
    ApprovalDecisionRequest,
    ClarificationCreateRequest,
    ResumeFactResponse,
    StartTailoringRequest,
    TailoringSessionResponse,
)

router = APIRouter(prefix="/tailoring", tags=["Resume Tailoring"])


def _get_checkpointer(request: Request) -> object | None:
    mgr = getattr(request.app.state, "checkpointer_manager", None)
    if mgr is not None and getattr(mgr, "is_initialized", False):
        return mgr.saver
    return None


@router.post(
    "/sessions",
    response_model=TailoringSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def start_tailoring_session(
    payload: StartTailoringRequest,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> TailoringSessionResponse:
    """Start a new Resume Tailoring session and run Strategist (Agent A)."""
    svc = ResumeTailoringService(
        session=session,
        llm_provider=get_llm_provider(),
        checkpointer=_get_checkpointer(request),  # type: ignore[arg-type]
    )
    res = await svc.start_session(user_id=current_user.user_id, payload=payload)
    await session.commit()
    return res


@router.get("/sessions", response_model=list[TailoringSessionResponse])
async def list_tailoring_sessions(
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[TailoringSessionResponse]:
    """List tailoring sessions owned by the authenticated user."""
    svc = ResumeTailoringService(
        session=session,
        llm_provider=get_llm_provider(),
        checkpointer=_get_checkpointer(request),  # type: ignore[arg-type]
    )
    return await svc.list_sessions(user_id=current_user.user_id)


@router.get("/sessions/{session_id}", response_model=TailoringSessionResponse)
async def get_tailoring_session(
    session_id: UUID,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> TailoringSessionResponse:
    """Retrieve a tailoring session, strategy, resume content, QA report, and artifacts."""
    svc = ResumeTailoringService(
        session=session,
        llm_provider=get_llm_provider(),
        checkpointer=_get_checkpointer(request),  # type: ignore[arg-type]
    )
    try:
        return await svc.get_session(
            user_id=current_user.user_id, session_id=session_id
        )
    except TailoringNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc


@router.post(
    "/sessions/{session_id}/strategy/approve",
    response_model=TailoringSessionResponse,
)
async def approve_tailoring_strategy(
    session_id: UUID,
    payload: ApprovalDecisionRequest,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> TailoringSessionResponse:
    """Approve or reject the tailoring strategy (Approval A) and run Writer + QA."""
    svc = ResumeTailoringService(
        session=session,
        llm_provider=get_llm_provider(),
        checkpointer=_get_checkpointer(request),  # type: ignore[arg-type]
    )
    try:
        res = await svc.approve_strategy(
            user_id=current_user.user_id, session_id=session_id, decision=payload
        )
        await session.commit()
        return res
    except TailoringNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc


@router.post(
    "/sessions/{session_id}/clarifications",
    response_model=ResumeFactResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_clarification(
    session_id: UUID,
    payload: ClarificationCreateRequest,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ResumeFactResponse:
    """Store a candidate-approved clarification as a separate immutable ResumeFact."""
    svc = ResumeTailoringService(
        session=session,
        llm_provider=get_llm_provider(),
        checkpointer=_get_checkpointer(request),  # type: ignore[arg-type]
    )
    try:
        ts = await svc.get_session(user_id=current_user.user_id, session_id=session_id)
        fact = await svc.add_clarification(
            user_id=current_user.user_id,
            master_resume_id=ts.master_resume_id,
            payload=payload,
        )
        await session.commit()
        return fact
    except TailoringNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc


@router.post(
    "/sessions/{session_id}/final/approve",
    response_model=TailoringSessionResponse,
)
async def approve_final_resume(
    session_id: UUID,
    payload: ApprovalDecisionRequest,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> TailoringSessionResponse:
    """Approve or reject the final tailored resume (Approval B) and generate artifacts."""
    svc = ResumeTailoringService(
        session=session,
        llm_provider=get_llm_provider(),
        checkpointer=_get_checkpointer(request),  # type: ignore[arg-type]
    )
    try:
        res = await svc.approve_final_resume(
            user_id=current_user.user_id, session_id=session_id, decision=payload
        )
        await session.commit()
        return res
    except TailoringNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc


@router.get("/artifacts/{artifact_id}/download")
async def download_tailored_artifact(
    artifact_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    """Download a validated .pdf or .tex artifact owned by the authenticated user."""
    stmt = (
        select(ResumeArtifact)
        .join(TailoredResume, ResumeArtifact.tailored_resume_id == TailoredResume.id)
        .where(
            ResumeArtifact.id == artifact_id,
            TailoredResume.user_id == current_user.user_id,
        )
    )
    artifact = (await session.execute(stmt)).scalar_one_or_none()
    if artifact is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Artifact not found.",
        )
    if artifact.validation_status != "PASSED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Artifact failed validation and cannot be downloaded.",
        )

    file_path = Path(artifact.storage_path)
    if not file_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Artifact file is missing from storage.",
        )

    media_type = (
        "application/pdf"
        if artifact.artifact_type == "pdf"
        else "application/x-tex; charset=utf-8"
    )
    return Response(
        content=file_path.read_bytes(),
        media_type=media_type,
        headers={
            "Content-Disposition": (
                f'attachment; filename="tailored_resume.{artifact.artifact_type}"'
            )
        },
    )
