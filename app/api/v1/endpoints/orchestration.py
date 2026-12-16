"""Authenticated FastAPI endpoints for Landr orchestration, executions, and approvals."""

from typing import Any, List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import AuthenticatedUser, get_current_user
from app.database.session import get_db_session
from app.orchestration.approvals.service import (
    ApprovalNotFoundError,
    ApprovalPermissionError,
    ApprovalService,
    ApprovalStateError,
)
from app.orchestration.monitoring.monitor import ExecutionMonitorService
from app.orchestration.schemas.landr_schemas import (
    ApprovalResponseRequest,
    ApprovalSummary,
    AuditEventSummary,
    ExecutionResponse,
    StartWorkflowRequest,
    WorkflowStatusResponse,
)
from app.orchestration.services.landr_service import LandrOrchestratorService

router = APIRouter()


def _get_checkpointer_from_request(request: Request) -> Any:
    mgr = getattr(request.app.state, "checkpointer_manager", None)
    if mgr is not None and getattr(mgr, "is_initialized", False):
        return mgr.get_saver()
    return None


def _build_service(request: Request, db: AsyncSession) -> LandrOrchestratorService:
    checkpointer = _get_checkpointer_from_request(request)
    if checkpointer is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Persistent LangGraph checkpointer is not initialized (PostgreSQL unavailable).",
        )
    return LandrOrchestratorService(session=db, checkpointer=checkpointer)


@router.post(
    "/workflows/start",
    response_model=ExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Start a Landr orchestration workflow",
)
async def start_workflow(
    payload: StartWorkflowRequest,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> ExecutionResponse:
    service = _build_service(request, db)
    return await service.start_workflow(
        user_id=current_user.user_id,
        user_request=payload.user_request,
        task_type=payload.task_type,
        thread_id=payload.thread_id,
        candidate_id=payload.candidate_id,
        user_permissions=current_user.permissions,
    )


@router.get(
    "/executions",
    response_model=List[ExecutionResponse],
    summary="List workflow executions for the authenticated user",
)
async def list_executions(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> List[ExecutionResponse]:
    monitor = ExecutionMonitorService(db)
    rows = await monitor.list_executions_for_user(
        user_id=current_user.user_id, limit=limit, offset=offset
    )
    return [ExecutionResponse.model_validate(r) for r in rows]


@router.get(
    "/executions/{execution_id}",
    response_model=ExecutionResponse,
    summary="Get execution details by ID",
)
async def get_execution(
    execution_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> ExecutionResponse:
    monitor = ExecutionMonitorService(db)
    row = await monitor.get_execution_for_user(execution_id, current_user.user_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Execution not found."
        )
    return ExecutionResponse.model_validate(row)


@router.get(
    "/executions/{execution_id}/events",
    response_model=List[AuditEventSummary],
    summary="Get audit events for an execution",
)
async def get_execution_events(
    execution_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> List[AuditEventSummary]:
    monitor = ExecutionMonitorService(db)
    row = await monitor.get_execution_for_user(execution_id, current_user.user_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Execution not found."
        )
    events = await monitor.get_events_for_execution(execution_id, current_user.user_id)
    return [AuditEventSummary.model_validate(e) for e in events]


@router.get(
    "/approvals/pending",
    response_model=List[ApprovalSummary],
    summary="List pending human approvals for the authenticated user",
)
async def list_pending_approvals(
    limit: int = Query(default=50, ge=1, le=100),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> List[ApprovalSummary]:
    service = ApprovalService(db)
    rows = await service.list_pending_for_user(current_user.user_id, limit=limit)
    return [ApprovalSummary.model_validate(r) for r in rows]


@router.post(
    "/approvals/{approval_id}/respond",
    response_model=ExecutionResponse,
    summary="Approve or reject a pending request and resume workflow",
)
async def respond_to_approval(
    approval_id: UUID,
    payload: ApprovalResponseRequest,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> ExecutionResponse:
    service = _build_service(request, db)
    try:
        return await service.respond_and_resume(
            approval_id=approval_id,
            user_id=current_user.user_id,
            approved=payload.approved,
            comments=payload.comments,
            user_permissions=current_user.permissions,
        )
    except ApprovalNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except ApprovalPermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)
        ) from exc
    except ApprovalStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc


@router.get(
    "/workflows/{thread_id}/status",
    response_model=WorkflowStatusResponse,
    summary="Get workflow checkpoint status for a thread",
)
async def get_workflow_status(
    thread_id: str,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> WorkflowStatusResponse:
    service = _build_service(request, db)
    status_resp = await service.get_workflow_status(thread_id, current_user.user_id)
    if status_resp is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workflow thread not found."
        )
    return status_resp
