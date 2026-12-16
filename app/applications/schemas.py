"""Pydantic schemas for job application tracking."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.models import ApplicationStatus


class ApplicationCreateRequest(BaseModel):
    """Request to register a new job application."""

    job_id: UUID | None = None
    company_name: str = Field(..., min_length=1, max_length=255)
    job_title: str = Field(..., min_length=1, max_length=255)
    job_location: str | None = Field(default=None, max_length=255)
    job_url: str | None = Field(default=None, max_length=2048)
    source: str | None = Field(default=None, max_length=100)
    source_job_id: str | None = Field(default=None, max_length=255)
    application_status: ApplicationStatus = ApplicationStatus.SAVED
    application_date: datetime | None = None
    deadline: datetime | None = None
    notes: str | None = None
    next_action: str | None = Field(default=None, max_length=500)
    next_action_date: datetime | None = None


class ApplicationStatusUpdateRequest(BaseModel):
    """Request to update an application's status."""

    new_status: ApplicationStatus
    application_date: datetime | None = None
    notes: str | None = None
    allow_correction: bool = False


class ApplicationNoteRequest(BaseModel):
    """Request to add or update notes on an application."""

    notes: str = Field(..., min_length=1, max_length=5000)


class ApplicationNextActionRequest(BaseModel):
    """Request to set the next action and optional date."""

    next_action: str = Field(..., min_length=1, max_length=500)
    next_action_date: datetime | None = None


class ApplicationStatusEventResponse(BaseModel):
    """Immutable status history event."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    job_application_id: UUID
    previous_status: str | None
    new_status: str
    event_timestamp: datetime
    update_source: str
    actor: str
    notes: str | None = None
    related_execution_id: UUID | None = None


class ApplicationResponse(BaseModel):
    """Job application tracker record."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: str
    job_id: UUID | None = None
    company_name: str
    job_title: str
    job_location: str | None = None
    job_url: str | None = None
    source: str | None = None
    source_job_id: str | None = None
    discovered_at: datetime
    application_status: ApplicationStatus
    application_date: datetime | None = None
    last_status_update: datetime
    deadline: datetime | None = None
    notes: str | None = None
    next_action: str | None = None
    next_action_date: datetime | None = None
    associated_resume_version_id: UUID | None = None
    created_at: datetime
    updated_at: datetime


class ApplicationSummaryResponse(BaseModel):
    """Database-derived application portfolio summary."""

    total_opportunities: int
    saved: int
    not_applied: int
    applied: int
    assessment: int
    interview: int
    offer: int
    rejected: int
    withdrawn: int
    expired: int
    pending_responses: int


class ApplicationFilterParams(BaseModel):
    """Filter parameters for listing applications."""

    status: ApplicationStatus | None = None
    company: str | None = None
    job_title: str | None = None
    location: str | None = None
    keyword: str | None = None
    pending_only: bool = False
    not_applied_only: bool = False


class IntakeResult(BaseModel):
    """Result of automatic JD application intake."""

    created: bool
    duplicate_detected: bool
    match_reason: str | None = None
    application: ApplicationResponse
    confirmation_prompt: str


class NaturalLanguageAgentRequest(BaseModel):
    """Request to the Application Manager Agent."""

    message: str = Field(..., min_length=1, max_length=4000)
    thread_id: str | None = None
    application_id: UUID | None = None


class NaturalLanguageAgentResponse(BaseModel):
    """Response from the Application Manager Agent."""

    execution_id: UUID
    thread_id: str
    intent: str
    status: str
    reply: str
    clarification_needed: bool = False
    approval_required: bool = False
    approval_id: UUID | None = None
    tool_used: str | None = None
    verified: bool = False
    application: ApplicationResponse | None = None
    applications: list[ApplicationResponse] | None = None
    summary: ApplicationSummaryResponse | None = None
