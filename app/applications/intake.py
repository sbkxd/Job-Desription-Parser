"""Automatic job application intake and layered duplicate detection."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.applications.schemas import ApplicationResponse, IntakeResult
from app.models.models import (
    ApplicationStatus,
    ApplicationStatusEvent,
    JobApplication,
)

INTAKE_CONFIRMATION_PROMPT = (
    "Landr has added this opportunity to your tracker. Have you already applied?"
)


def normalize_text(value: str | None) -> str:
    """Normalize company or job title for safe duplicate comparison."""
    if not value:
        return ""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", value.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def canonicalize_url(url: str | None) -> str | None:
    """Normalize a job URL for exact canonical comparison."""
    if not url:
        return None
    return url.strip().rstrip("/").lower()


async def find_duplicate_application(  # noqa: C901
    session: AsyncSession,
    *,
    user_id: str,
    job_id: UUID | None = None,
    job_url: str | None = None,
    source_job_id: str | None = None,
    company_name: str,
    job_title: str,
    job_location: str | None = None,
) -> tuple[JobApplication | None, str | None]:
    """Check for an existing application for the same user using layered rules.

    Layers:
    1. Exact job_id match
    2. Exact canonical URL match
    3. Exact source_job_id match
    4. Normalized company + job_title (+ location when both provided)
    """
    stmt = select(JobApplication).where(JobApplication.user_id == user_id)
    result = await session.execute(stmt)
    existing_apps = list(result.scalars().all())

    if job_id is not None:
        for app in existing_apps:
            if app.job_id == job_id:
                return app, "exact_job_id"

    norm_url = canonicalize_url(job_url)
    if norm_url:
        for app in existing_apps:
            if canonicalize_url(app.job_url) == norm_url:
                return app, "exact_canonical_url"

    if source_job_id:
        for app in existing_apps:
            app_source_id = getattr(app, "source_job_id", None)
            if app_source_id and app_source_id == source_job_id:
                return app, "exact_source_job_id"

    norm_company = normalize_text(company_name)
    norm_title = normalize_text(job_title)
    norm_loc = normalize_text(job_location)

    for app in existing_apps:
        if (
            normalize_text(app.company_name) == norm_company
            and normalize_text(app.job_title) == norm_title
        ):
            existing_loc = normalize_text(app.job_location)
            if norm_loc and existing_loc and norm_loc != existing_loc:
                continue
            return app, "normalized_company_and_title"

    return None, None


async def intake_job_application(
    session: AsyncSession,
    *,
    user_id: str,
    job_id: UUID | None,
    company_name: str,
    job_title: str,
    job_location: str | None = None,
    job_url: str | None = None,
    source: str | None = None,
    source_job_id: str | None = None,
    actor: str = "application_manager_intake",
) -> IntakeResult:
    """Register a newly analysed JD in the user's application tracker as SAVED."""
    existing, match_reason = await find_duplicate_application(
        session,
        user_id=user_id,
        job_id=job_id,
        job_url=job_url,
        source_job_id=source_job_id,
        company_name=company_name,
        job_title=job_title,
        job_location=job_location,
    )
    if existing is not None:
        return IntakeResult(
            created=False,
            duplicate_detected=True,
            match_reason=match_reason,
            application=ApplicationResponse.model_validate(existing),
            confirmation_prompt=(
                f"This opportunity ({existing.company_name} - {existing.job_title}) "
                f"is already in your tracker with status '{existing.application_status.value}'."
            ),
        )

    now = datetime.now(timezone.utc)
    app = JobApplication(
        user_id=user_id,
        job_id=job_id,
        company_name=company_name,
        job_title=job_title,
        job_location=job_location,
        job_url=job_url,
        source=source,
        source_job_id=source_job_id,
        discovered_at=now,
        application_status=ApplicationStatus.SAVED,
        last_status_update=now,
    )
    session.add(app)
    await session.flush()

    event = ApplicationStatusEvent(
        job_application_id=app.id,
        previous_status=None,
        new_status=ApplicationStatus.SAVED.value,
        event_timestamp=now,
        update_source="jd_intake",
        actor=actor,
        notes="Automatic intake from JD analysis",
    )
    session.add(event)
    await session.flush()
    await session.refresh(app)

    return IntakeResult(
        created=True,
        duplicate_detected=False,
        match_reason=None,
        application=ApplicationResponse.model_validate(app),
        confirmation_prompt=INTAKE_CONFIRMATION_PROMPT,
    )
