"""Unified Continuous Workflow API endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
    status,
)
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import get_llm_provider
from app.api.dependencies.auth import AuthenticatedUser, get_current_user
from app.database.session import get_db_session
from app.models.models import ApplicationStatus
from app.orchestration.continuous.workflow import (
    ContinuousWorkflowResponse,
    ContinuousWorkflowService,
)

router = APIRouter(prefix="/workflow", tags=["Continuous Workflow"])


def _get_checkpointer(request: Request) -> object | None:
    mgr = getattr(request.app.state, "checkpointer_manager", None)
    if mgr is not None and getattr(mgr, "is_initialized", False):
        return mgr.saver
    return None


class ConfirmApplicationRequest(BaseModel):
    thread_id: str
    execution_id: UUID
    application_id: UUID
    master_resume_id: str
    job_title: str
    company_name: str
    job_description: str
    application_status: ApplicationStatus
    template_id: str = "ats_classic"


class WorkflowApprovalRequest(BaseModel):
    thread_id: str
    execution_id: UUID
    tailoring_session_id: UUID
    approved: bool
    feedback: str | None = None


@router.post("/start", response_model=ContinuousWorkflowResponse)
async def start_continuous_workflow(
    request: Request,
    resume_pdf: UploadFile = File(...),  # noqa: B008
    job_description: str = Form(...),
    job_title: str = Form(...),
    company_name: str = Form(...),
    job_url: str | None = Form(default=None),
    template_id: str = Form(default="ats_classic"),
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ContinuousWorkflowResponse:
    """Stage 1–4: Upload Master Resume PDF + JD, parse, compute compatibility, and intake."""
    if not resume_pdf.filename or not resume_pdf.filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF files are supported for Master Resume upload.",
        )
    pdf_bytes = await resume_pdf.read()
    if len(pdf_bytes) > 10 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Resume PDF must be 10 MB or smaller.",
        )

    svc = ContinuousWorkflowService(
        session=session,
        llm_provider=get_llm_provider(),
        checkpointer=_get_checkpointer(request),  # type: ignore[arg-type]
    )
    try:
        res = await svc.start(
            user_id=current_user.user_id,
            resume_pdf_bytes=pdf_bytes,
            job_description=job_description,
            job_title=job_title,
            company_name=company_name,
            job_url=job_url,
            template_id=template_id,
        )
        await session.commit()
        return res
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.post("/confirm-application", response_model=ContinuousWorkflowResponse)
async def confirm_application_stage(
    payload: ConfirmApplicationRequest,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ContinuousWorkflowResponse:
    """Stage 4 -> Stage 5: Confirm application status and generate tailoring strategy."""
    svc = ContinuousWorkflowService(
        session=session,
        llm_provider=get_llm_provider(),
        checkpointer=_get_checkpointer(request),  # type: ignore[arg-type]
    )
    res = await svc.confirm_application_and_start_tailoring(
        user_id=current_user.user_id,
        thread_id=payload.thread_id,
        execution_id=payload.execution_id,
        application_id=payload.application_id,
        master_resume_id=payload.master_resume_id,
        job_title=payload.job_title,
        company_name=payload.company_name,
        job_description=payload.job_description,
        application_status=payload.application_status,
        template_id=payload.template_id,
    )
    await session.commit()
    return res


@router.post("/approve-strategy", response_model=ContinuousWorkflowResponse)
async def approve_strategy_stage(
    payload: WorkflowApprovalRequest,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ContinuousWorkflowResponse:
    """Stage 5 -> Stages 6–7: Approve strategy and run Writer + Evidence + QA."""
    svc = ContinuousWorkflowService(
        session=session,
        llm_provider=get_llm_provider(),
        checkpointer=_get_checkpointer(request),  # type: ignore[arg-type]
    )
    res = await svc.approve_strategy(
        user_id=current_user.user_id,
        thread_id=payload.thread_id,
        execution_id=payload.execution_id,
        tailoring_session_id=payload.tailoring_session_id,
        approved=payload.approved,
        feedback=payload.feedback,
    )
    await session.commit()
    return res


@router.post("/approve-final", response_model=ContinuousWorkflowResponse)
async def approve_final_stage(
    payload: WorkflowApprovalRequest,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ContinuousWorkflowResponse:
    """Stage 8–9: Approve final resume, compile PDF with Tectonic, validate, and persist."""
    svc = ContinuousWorkflowService(
        session=session,
        llm_provider=get_llm_provider(),
        checkpointer=_get_checkpointer(request),  # type: ignore[arg-type]
    )
    res = await svc.approve_final(
        user_id=current_user.user_id,
        thread_id=payload.thread_id,
        execution_id=payload.execution_id,
        tailoring_session_id=payload.tailoring_session_id,
        approved=payload.approved,
        feedback=payload.feedback,
    )
    await session.commit()
    return res
