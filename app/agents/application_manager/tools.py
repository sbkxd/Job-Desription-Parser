"""Typed Job, Application, and Export tools registered in CentralToolRegistry."""

from __future__ import annotations

import base64
from datetime import datetime
from typing import Any, cast
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.applications.export import export_applications_csv, export_applications_xlsx
from app.applications.intake import find_duplicate_application, intake_job_application
from app.applications.schemas import (
    ApplicationCreateRequest,
    ApplicationFilterParams,
    ApplicationNextActionRequest,
    ApplicationNoteRequest,
    ApplicationResponse,
    ApplicationStatusEventResponse,
    ApplicationStatusUpdateRequest,
    ApplicationSummaryResponse,
)
from app.applications.service import ApplicationService
from app.models.models import ApplicationStatus
from app.orchestration.tools.registry import (
    CentralToolRegistry,
    ToolCategory,
    ToolDefinition,
)

# ---------------------------------------------------------------------------
# Tool I/O Schemas
# ---------------------------------------------------------------------------


class SearchTrackedJobsInput(BaseModel):
    user_id: str
    company: str | None = None
    job_title: str | None = None
    keyword: str | None = None


class SearchTrackedJobsOutput(BaseModel):
    applications: list[ApplicationResponse]


class RegisterJobInput(BaseModel):
    user_id: str
    company_name: str
    job_title: str
    job_location: str | None = None
    job_url: str | None = None
    source: str | None = None
    source_job_id: str | None = None


class RegisterJobOutput(BaseModel):
    created: bool
    duplicate_detected: bool
    match_reason: str | None = None
    application: ApplicationResponse


class GetApplicationInput(BaseModel):
    user_id: str
    application_id: UUID


class GetApplicationOutput(BaseModel):
    application: ApplicationResponse


class ListApplicationsInput(BaseModel):
    user_id: str
    status: ApplicationStatus | None = None
    company: str | None = None
    job_title: str | None = None
    location: str | None = None
    keyword: str | None = None
    pending_only: bool = False
    not_applied_only: bool = False


class ListApplicationsOutput(BaseModel):
    applications: list[ApplicationResponse]


class UpdateApplicationStatusInput(BaseModel):
    user_id: str
    application_id: UUID
    new_status: ApplicationStatus
    application_date: datetime | None = None
    notes: str | None = None
    allow_correction: bool = False
    related_execution_id: UUID | None = None


class UpdateApplicationStatusOutput(BaseModel):
    application: ApplicationResponse


class AddApplicationNoteInput(BaseModel):
    user_id: str
    application_id: UUID
    notes: str


class AddApplicationNoteOutput(BaseModel):
    application: ApplicationResponse


class SetNextActionInput(BaseModel):
    user_id: str
    application_id: UUID
    next_action: str
    next_action_date: datetime | None = None


class SetNextActionOutput(BaseModel):
    application: ApplicationResponse


class GetStatusHistoryInput(BaseModel):
    user_id: str
    application_id: UUID


class GetStatusHistoryOutput(BaseModel):
    events: list[ApplicationStatusEventResponse]


class GetSummaryInput(BaseModel):
    user_id: str


class GetSummaryOutput(BaseModel):
    summary: ApplicationSummaryResponse


class ExportTrackerInput(BaseModel):
    user_id: str
    format: str = Field(default="csv", pattern="^(csv|xlsx)$")


class ExportTrackerOutput(BaseModel):
    filename: str
    content_type: str
    row_count: int
    content_base64: str


# ---------------------------------------------------------------------------
# Registration Helper
# ---------------------------------------------------------------------------


def register_application_manager_tools(  # noqa: C901
    registry: CentralToolRegistry,
    session: AsyncSession,
) -> None:
    """Register all Job, Application, and Export tools for the current session."""
    service = ApplicationService(session)

    async def _search_tracked_jobs(
        data: SearchTrackedJobsInput,
    ) -> SearchTrackedJobsOutput:
        apps = await service.list_applications(
            data.user_id,
            ApplicationFilterParams(
                company=data.company,
                job_title=data.job_title,
                keyword=data.keyword,
            ),
        )
        return SearchTrackedJobsOutput(applications=apps)

    async def _register_job(data: RegisterJobInput) -> RegisterJobOutput:
        result = await intake_job_application(
            session,
            user_id=data.user_id,
            job_id=None,
            company_name=data.company_name,
            job_title=data.job_title,
            job_location=data.job_location,
            job_url=data.job_url,
            source=data.source,
            source_job_id=data.source_job_id,
            actor="application_manager_agent",
        )
        return RegisterJobOutput(
            created=result.created,
            duplicate_detected=result.duplicate_detected,
            match_reason=result.match_reason,
            application=result.application,
        )

    async def _check_duplicate_job(data: RegisterJobInput) -> RegisterJobOutput:
        existing, reason = await find_duplicate_application(
            session,
            user_id=data.user_id,
            job_url=data.job_url,
            source_job_id=data.source_job_id,
            company_name=data.company_name,
            job_title=data.job_title,
            job_location=data.job_location,
        )
        if existing is not None:
            return RegisterJobOutput(
                created=False,
                duplicate_detected=True,
                match_reason=reason,
                application=ApplicationResponse.model_validate(existing),
            )
        app = await service.create_application(
            data.user_id,
            ApplicationCreateRequest(
                company_name=data.company_name,
                job_title=data.job_title,
                job_location=data.job_location,
                job_url=data.job_url,
                source=data.source,
                source_job_id=data.source_job_id,
            ),
            actor="application_manager_agent",
            update_source="agent_tool",
        )
        return RegisterJobOutput(
            created=True,
            duplicate_detected=False,
            match_reason=None,
            application=app,
        )

    async def _get_application(data: GetApplicationInput) -> GetApplicationOutput:
        app = await service.get_application(data.user_id, data.application_id)
        return GetApplicationOutput(application=app)

    async def _list_applications(
        data: ListApplicationsInput,
    ) -> ListApplicationsOutput:
        apps = await service.list_applications(
            data.user_id,
            ApplicationFilterParams(
                status=data.status,
                company=data.company,
                job_title=data.job_title,
                location=data.location,
                keyword=data.keyword,
                pending_only=data.pending_only,
                not_applied_only=data.not_applied_only,
            ),
        )
        return ListApplicationsOutput(applications=apps)

    async def _update_status(
        data: UpdateApplicationStatusInput,
    ) -> UpdateApplicationStatusOutput:
        app = await service.update_status(
            data.user_id,
            data.application_id,
            ApplicationStatusUpdateRequest(
                new_status=data.new_status,
                application_date=data.application_date,
                notes=data.notes,
                allow_correction=data.allow_correction,
            ),
            actor="application_manager_agent",
            update_source="agent_tool",
            related_execution_id=data.related_execution_id,
        )
        return UpdateApplicationStatusOutput(application=app)

    async def _add_note(data: AddApplicationNoteInput) -> AddApplicationNoteOutput:
        app = await service.add_note(
            data.user_id,
            data.application_id,
            ApplicationNoteRequest(notes=data.notes),
        )
        return AddApplicationNoteOutput(application=app)

    async def _set_next_action(data: SetNextActionInput) -> SetNextActionOutput:
        app = await service.set_next_action(
            data.user_id,
            data.application_id,
            ApplicationNextActionRequest(
                next_action=data.next_action,
                next_action_date=data.next_action_date,
            ),
        )
        return SetNextActionOutput(application=app)

    async def _get_history(data: GetStatusHistoryInput) -> GetStatusHistoryOutput:
        events = await service.get_status_history(data.user_id, data.application_id)
        return GetStatusHistoryOutput(events=events)

    async def _get_summary(data: GetSummaryInput) -> GetSummaryOutput:
        summary = await service.get_summary(data.user_id)
        return GetSummaryOutput(summary=summary)

    async def _export_csv(data: ExportTrackerInput) -> ExportTrackerOutput:
        apps = await service.list_applications(data.user_id)
        raw = export_applications_csv(apps)
        return ExportTrackerOutput(
            filename="landr_applications.csv",
            content_type="text/csv",
            row_count=len(apps),
            content_base64=base64.b64encode(raw).decode("ascii"),
        )

    async def _export_xlsx(data: ExportTrackerInput) -> ExportTrackerOutput:
        apps = await service.list_applications(data.user_id)
        raw = export_applications_xlsx(apps)
        return ExportTrackerOutput(
            filename="landr_applications.xlsx",
            content_type=(
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ),
            row_count=len(apps),
            content_base64=base64.b64encode(raw).decode("ascii"),
        )

    tools = [
        ToolDefinition(
            name="search_tracked_jobs",
            description="Search tracked job applications for a user by company, title, or keyword.",
            category=ToolCategory.JOB,
            input_schema=SearchTrackedJobsInput,
            output_schema=SearchTrackedJobsOutput,
            handler=cast(Any, _search_tracked_jobs),
            required_permissions={"applications:read"},
            read_only=True,
            idempotent=True,
        ),
        ToolDefinition(
            name="register_job_opportunity",
            description="Register a job opportunity in the user's tracker with duplicate detection.",
            category=ToolCategory.JOB,
            input_schema=RegisterJobInput,
            output_schema=RegisterJobOutput,
            handler=cast(Any, _register_job),
            required_permissions={"applications:write"},
            read_only=False,
            idempotent=True,
        ),
        ToolDefinition(
            name="check_duplicate_job",
            description="Check if a job opportunity already exists in the user's tracker.",
            category=ToolCategory.JOB,
            input_schema=RegisterJobInput,
            output_schema=RegisterJobOutput,
            handler=cast(Any, _check_duplicate_job),
            required_permissions={"applications:read"},
            read_only=True,
            idempotent=True,
        ),
        ToolDefinition(
            name="get_application",
            description="Retrieve a single job application by ID.",
            category=ToolCategory.APPLICATION,
            input_schema=GetApplicationInput,
            output_schema=GetApplicationOutput,
            handler=cast(Any, _get_application),
            required_permissions={"applications:read"},
            read_only=True,
            idempotent=True,
        ),
        ToolDefinition(
            name="list_applications",
            description="List and filter job applications for the authenticated user.",
            category=ToolCategory.APPLICATION,
            input_schema=ListApplicationsInput,
            output_schema=ListApplicationsOutput,
            handler=cast(Any, _list_applications),
            required_permissions={"applications:read"},
            read_only=True,
            idempotent=True,
        ),
        ToolDefinition(
            name="update_application_status",
            description="Validate and update an application's status with immutable history.",
            category=ToolCategory.APPLICATION,
            input_schema=UpdateApplicationStatusInput,
            output_schema=UpdateApplicationStatusOutput,
            handler=cast(Any, _update_status),
            required_permissions={"applications:write"},
            read_only=False,
            idempotent=False,
        ),
        ToolDefinition(
            name="add_application_note",
            description="Add a note to an existing job application.",
            category=ToolCategory.APPLICATION,
            input_schema=AddApplicationNoteInput,
            output_schema=AddApplicationNoteOutput,
            handler=cast(Any, _add_note),
            required_permissions={"applications:write"},
            read_only=False,
            idempotent=False,
        ),
        ToolDefinition(
            name="set_application_next_action",
            description="Set the next action and optional date for a job application.",
            category=ToolCategory.APPLICATION,
            input_schema=SetNextActionInput,
            output_schema=SetNextActionOutput,
            handler=cast(Any, _set_next_action),
            required_permissions={"applications:write"},
            read_only=False,
            idempotent=True,
        ),
        ToolDefinition(
            name="get_application_status_history",
            description="Retrieve immutable status transition history for an application.",
            category=ToolCategory.APPLICATION,
            input_schema=GetStatusHistoryInput,
            output_schema=GetStatusHistoryOutput,
            handler=cast(Any, _get_history),
            required_permissions={"applications:read"},
            read_only=True,
            idempotent=True,
        ),
        ToolDefinition(
            name="get_application_summary",
            description="Compute database-derived portfolio summary statistics.",
            category=ToolCategory.APPLICATION,
            input_schema=GetSummaryInput,
            output_schema=GetSummaryOutput,
            handler=cast(Any, _get_summary),
            required_permissions={"applications:read"},
            read_only=True,
            idempotent=True,
        ),
        ToolDefinition(
            name="export_application_tracker_csv",
            description="Export the user's application tracker as CSV.",
            category=ToolCategory.EXPORT,
            input_schema=ExportTrackerInput,
            output_schema=ExportTrackerOutput,
            handler=cast(Any, _export_csv),
            required_permissions={"applications:export"},
            read_only=True,
            idempotent=True,
        ),
        ToolDefinition(
            name="export_application_tracker_xlsx",
            description="Export the user's application tracker as XLSX.",
            category=ToolCategory.EXPORT,
            input_schema=ExportTrackerInput,
            output_schema=ExportTrackerOutput,
            handler=cast(Any, _export_xlsx),
            required_permissions={"applications:export"},
            read_only=True,
            idempotent=True,
        ),
    ]

    for tool_def in tools:
        try:
            registry.register(tool_def)
        except ValueError:
            pass
