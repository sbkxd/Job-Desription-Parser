"""Typed schemas for the Job Application Manager Agent."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.applications.schemas import ApplicationResponse, ApplicationSummaryResponse
from app.models.models import ApplicationStatus


class ApplicationIntent(str, Enum):
    """Supported natural-language intents for the Application Manager Agent."""

    REGISTER_JOB = "REGISTER_JOB"
    CONFIRM_APPLIED = "CONFIRM_APPLIED"
    UPDATE_APPLICATION_STATUS = "UPDATE_APPLICATION_STATUS"
    ADD_APPLICATION_NOTE = "ADD_APPLICATION_NOTE"
    SET_NEXT_ACTION = "SET_NEXT_ACTION"
    LIST_APPLICATIONS = "LIST_APPLICATIONS"
    FILTER_APPLICATIONS = "FILTER_APPLICATIONS"
    GET_APPLICATION_DETAILS = "GET_APPLICATION_DETAILS"
    GET_APPLICATION_SUMMARY = "GET_APPLICATION_SUMMARY"
    GET_PENDING_RESPONSES = "GET_PENDING_RESPONSES"
    GET_NOT_APPLIED_JOBS = "GET_NOT_APPLIED_JOBS"
    GET_INTERVIEWS = "GET_INTERVIEWS"
    GET_OFFERS = "GET_OFFERS"
    EXPORT_APPLICATION_TRACKER = "EXPORT_APPLICATION_TRACKER"
    CLARIFY_REQUEST = "CLARIFY_REQUEST"


class IntentClassificationResult(BaseModel):
    """Structured output from Gemini intent & entity extraction."""

    intent: ApplicationIntent
    company_name: str | None = None
    job_title: str | None = None
    job_location: str | None = None
    job_url: str | None = None
    target_status: ApplicationStatus | None = None
    date_reference: str | None = None
    resolved_iso_date: datetime | None = None
    note_text: str | None = None
    next_action: str | None = None
    export_format: str | None = Field(default=None, pattern="^(csv|xlsx)$")
    clarification_question: str | None = None
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)


class ApplicationManagerState(BaseModel):
    """Typed state for the Application Manager LangGraph subgraph."""

    execution_id: UUID
    thread_id: str
    user_id: str
    user_message: str
    application_id: UUID | None = None
    today_iso: str
    intent_result: IntentClassificationResult | None = None
    matched_applications: list[ApplicationResponse] = Field(default_factory=list)
    selected_application: ApplicationResponse | None = None
    selected_tool: str | None = None
    tool_output: dict[str, Any] = Field(default_factory=dict)
    verified: bool = False
    clarification_needed: bool = False
    approval_required: bool = False
    approval_id: UUID | None = None
    reply: str = ""
    summary: ApplicationSummaryResponse | None = None
    status: str = "RUNNING"
    error: str | None = None
