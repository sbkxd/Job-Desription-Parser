"""Authenticated API endpoints for Job Application Tracking and Agentic Management."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.application_manager.agent import ApplicationManagerAgent
from app.ai import get_llm_provider
from app.api.dependencies.auth import AuthenticatedUser, get_current_user
from app.applications.export import export_applications_csv, export_applications_xlsx
from app.applications.intake import intake_job_application
from app.applications.lifecycle import InvalidStatusTransitionError
from app.applications.schemas import (
    ApplicationCreateRequest,
    ApplicationFilterParams,
    ApplicationNextActionRequest,
    ApplicationNoteRequest,
    ApplicationResponse,
    ApplicationStatusEventResponse,
    ApplicationStatusUpdateRequest,
    ApplicationSummaryResponse,
    IntakeResult,
    NaturalLanguageAgentRequest,
    NaturalLanguageAgentResponse,
)
from app.applications.service import (
    ApplicationNotFoundError,
    ApplicationService,
    DuplicateApplicationError,
)
from app.database.session import get_db_session
from app.models.models import ApplicationStatus

router = APIRouter(prefix="/applications", tags=["applications"])


@router.get("/summary", response_model=ApplicationSummaryResponse)
async def get_application_summary(
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ApplicationSummaryResponse:
    """Return database-derived portfolio summary statistics."""
    service = ApplicationService(session)
    return await service.get_summary(current_user.user_id)


@router.get("/export/csv")
async def export_tracker_csv(
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    """Export the authenticated user's application tracker as CSV."""
    service = ApplicationService(session)
    apps = await service.list_applications(current_user.user_id)
    content = export_applications_csv(apps)
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="landr_applications.csv"'
        },
    )


@router.get("/export/xlsx")
async def export_tracker_xlsx(
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    """Export the authenticated user's application tracker as XLSX."""
    service = ApplicationService(session)
    apps = await service.list_applications(current_user.user_id)
    content = export_applications_xlsx(apps)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="landr_applications.xlsx"'
        },
    )


@router.post(
    "/intake", response_model=IntakeResult, status_code=status.HTTP_201_CREATED
)
async def intake_application(
    payload: ApplicationCreateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> IntakeResult:
    """Run automatic JD application intake with layered duplicate detection."""
    result = await intake_job_application(
        session,
        user_id=current_user.user_id,
        job_id=payload.job_id,
        company_name=payload.company_name,
        job_title=payload.job_title,
        job_location=payload.job_location,
        job_url=payload.job_url,
        source=payload.source,
        source_job_id=payload.source_job_id,
        actor=current_user.user_id,
    )
    await session.commit()
    return result


@router.post("/agent", response_model=NaturalLanguageAgentResponse)
async def run_application_agent(
    payload: NaturalLanguageAgentRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> NaturalLanguageAgentResponse:
    """Send a natural-language request to the Job Application Manager Agent."""
    llm_provider = get_llm_provider()
    agent = ApplicationManagerAgent(session=session, llm_provider=llm_provider)
    response = await agent.handle_message(
        user_id=current_user.user_id,
        user_permissions=current_user.permissions,
        message=payload.message,
        thread_id=payload.thread_id,
        application_id=payload.application_id,
    )
    await session.commit()
    return response


@router.get("", response_model=list[ApplicationResponse])
async def list_applications(
    status_filter: ApplicationStatus | None = Query(default=None, alias="status"),
    company: str | None = Query(default=None),
    job_title: str | None = Query(default=None),
    location: str | None = Query(default=None),
    keyword: str | None = Query(default=None),
    pending_only: bool = Query(default=False),
    not_applied_only: bool = Query(default=False),
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[ApplicationResponse]:
    """List tracked applications for the authenticated user."""
    service = ApplicationService(session)
    filters = ApplicationFilterParams(
        status=status_filter,
        company=company,
        job_title=job_title,
        location=location,
        keyword=keyword,
        pending_only=pending_only,
        not_applied_only=not_applied_only,
    )
    return await service.list_applications(current_user.user_id, filters)


@router.post(
    "", response_model=ApplicationResponse, status_code=status.HTTP_201_CREATED
)
async def create_application(
    payload: ApplicationCreateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ApplicationResponse:
    """Create a new tracked job application."""
    service = ApplicationService(session)
    try:
        app = await service.create_application(
            current_user.user_id,
            payload,
            actor=current_user.user_id,
        )
        await session.commit()
        return app
    except DuplicateApplicationError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.get("/{application_id}", response_model=ApplicationResponse)
async def get_application(
    application_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ApplicationResponse:
    """Retrieve a single tracked application owned by the user."""
    service = ApplicationService(session)
    try:
        return await service.get_application(current_user.user_id, application_id)
    except ApplicationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.patch("/{application_id}/status", response_model=ApplicationResponse)
async def update_application_status(
    application_id: UUID,
    payload: ApplicationStatusUpdateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ApplicationResponse:
    """Update an application's status with lifecycle validation."""
    service = ApplicationService(session)
    try:
        app = await service.update_status(
            current_user.user_id,
            application_id,
            payload,
            actor=current_user.user_id,
        )
        await session.commit()
        return app
    except ApplicationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except InvalidStatusTransitionError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.post("/{application_id}/notes", response_model=ApplicationResponse)
async def add_application_note(
    application_id: UUID,
    payload: ApplicationNoteRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ApplicationResponse:
    """Add a note to an owned application."""
    service = ApplicationService(session)
    try:
        app = await service.add_note(current_user.user_id, application_id, payload)
        await session.commit()
        return app
    except ApplicationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.patch("/{application_id}/next-action", response_model=ApplicationResponse)
async def set_application_next_action(
    application_id: UUID,
    payload: ApplicationNextActionRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ApplicationResponse:
    """Set the next action on an owned application."""
    service = ApplicationService(session)
    try:
        app = await service.set_next_action(
            current_user.user_id, application_id, payload
        )
        await session.commit()
        return app
    except ApplicationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.get(
    "/{application_id}/history", response_model=list[ApplicationStatusEventResponse]
)
async def get_application_history(
    application_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[ApplicationStatusEventResponse]:
    """Return immutable status history for an owned application."""
    service = ApplicationService(session)
    try:
        return await service.get_status_history(current_user.user_id, application_id)
    except ApplicationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
