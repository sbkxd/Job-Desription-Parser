"""Service layer for job application tracking, filtering, and status updates."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.applications.intake import find_duplicate_application
from app.applications.lifecycle import (
    NOT_APPLIED_STATUSES,
    PENDING_RESPONSE_STATUSES,
    validate_status_transition,
)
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
from app.models.models import (
    ApplicationStatus,
    ApplicationStatusEvent,
    JobApplication,
)


class ApplicationNotFoundError(LookupError):
    """Raised when an application does not exist or is not owned by the user."""


class DuplicateApplicationError(ValueError):
    """Raised when creating an application that already exists for the user."""


class ApplicationService:
    """Deterministic business logic for job application management."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_application(
        self,
        user_id: str,
        payload: ApplicationCreateRequest,
        *,
        actor: str = "user",
        update_source: str = "api",
    ) -> ApplicationResponse:
        """Create a new tracked application and record its initial status event."""
        existing, reason = await find_duplicate_application(
            self.session,
            user_id=user_id,
            job_id=payload.job_id,
            job_url=payload.job_url,
            source_job_id=payload.source_job_id,
            company_name=payload.company_name,
            job_title=payload.job_title,
            job_location=payload.job_location,
        )
        if existing is not None:
            raise DuplicateApplicationError(
                f"Duplicate application detected ({reason}): {existing.id}"
            )

        now = datetime.now(timezone.utc)
        app = JobApplication(
            user_id=user_id,
            job_id=payload.job_id,
            company_name=payload.company_name,
            job_title=payload.job_title,
            job_location=payload.job_location,
            job_url=payload.job_url,
            source=payload.source,
            source_job_id=payload.source_job_id,
            discovered_at=now,
            application_status=payload.application_status,
            application_date=payload.application_date,
            last_status_update=now,
            deadline=payload.deadline,
            notes=payload.notes,
            next_action=payload.next_action,
            next_action_date=payload.next_action_date,
        )
        self.session.add(app)
        await self.session.flush()

        event = ApplicationStatusEvent(
            job_application_id=app.id,
            previous_status=None,
            new_status=payload.application_status.value,
            event_timestamp=now,
            update_source=update_source,
            actor=actor,
            notes=payload.notes,
        )
        self.session.add(event)
        await self.session.flush()
        await self.session.refresh(app)
        return ApplicationResponse.model_validate(app)

    async def get_application(
        self, user_id: str, application_id: UUID
    ) -> ApplicationResponse:
        """Retrieve a single application owned by user_id."""
        app = await self._get_owned_orm(user_id, application_id)
        return ApplicationResponse.model_validate(app)

    async def list_applications(
        self,
        user_id: str,
        filters: ApplicationFilterParams | None = None,
    ) -> list[ApplicationResponse]:
        """List applications owned by user_id with optional filtering."""
        stmt = (
            select(JobApplication)
            .where(JobApplication.user_id == user_id)
            .order_by(JobApplication.last_status_update.desc())
        )
        result = await self.session.execute(stmt)
        apps = list(result.scalars().all())

        if filters:
            apps = self._apply_filters(apps, filters)

        return [ApplicationResponse.model_validate(a) for a in apps]

    async def update_status(
        self,
        user_id: str,
        application_id: UUID,
        payload: ApplicationStatusUpdateRequest,
        *,
        actor: str = "user",
        update_source: str = "api",
        related_execution_id: UUID | None = None,
    ) -> ApplicationResponse:
        """Validate and persist a status transition with an immutable history event."""
        app = await self._get_owned_orm(user_id, application_id)
        previous_status = app.application_status

        validate_status_transition(
            previous_status,
            payload.new_status,
            allow_correction=payload.allow_correction,
        )

        now = datetime.now(timezone.utc)
        app.application_status = payload.new_status
        app.last_status_update = now
        if payload.application_date is not None:
            app.application_date = payload.application_date

        event = ApplicationStatusEvent(
            job_application_id=app.id,
            previous_status=previous_status.value,
            new_status=payload.new_status.value,
            event_timestamp=now,
            update_source=update_source,
            actor=actor,
            notes=payload.notes,
            related_execution_id=related_execution_id,
        )
        self.session.add(event)
        await self.session.flush()
        await self.session.refresh(app)
        return ApplicationResponse.model_validate(app)

    async def add_note(
        self,
        user_id: str,
        application_id: UUID,
        payload: ApplicationNoteRequest,
    ) -> ApplicationResponse:
        """Append or set notes on an owned application."""
        app = await self._get_owned_orm(user_id, application_id)
        if app.notes:
            app.notes = f"{app.notes}\n{payload.notes}"
        else:
            app.notes = payload.notes
        await self.session.flush()
        await self.session.refresh(app)
        return ApplicationResponse.model_validate(app)

    async def set_next_action(
        self,
        user_id: str,
        application_id: UUID,
        payload: ApplicationNextActionRequest,
    ) -> ApplicationResponse:
        """Set next_action and optional next_action_date on an owned application."""
        app = await self._get_owned_orm(user_id, application_id)
        app.next_action = payload.next_action
        if payload.next_action_date is not None:
            app.next_action_date = payload.next_action_date
        await self.session.flush()
        await self.session.refresh(app)
        return ApplicationResponse.model_validate(app)

    async def get_status_history(
        self,
        user_id: str,
        application_id: UUID,
    ) -> list[ApplicationStatusEventResponse]:
        """Return immutable status history for an owned application."""
        await self._get_owned_orm(user_id, application_id)
        stmt = (
            select(ApplicationStatusEvent)
            .where(ApplicationStatusEvent.job_application_id == application_id)
            .order_by(ApplicationStatusEvent.event_timestamp.asc())
        )
        result = await self.session.execute(stmt)
        events = list(result.scalars().all())
        return [ApplicationStatusEventResponse.model_validate(e) for e in events]

    async def get_summary(self, user_id: str) -> ApplicationSummaryResponse:
        """Compute database-derived portfolio summary statistics for user_id."""
        apps = await self.list_applications(user_id)
        counts = dict.fromkeys(ApplicationStatus, 0)
        for app in apps:
            counts[app.application_status] += 1

        pending = sum(counts[s] for s in PENDING_RESPONSE_STATUSES)
        return ApplicationSummaryResponse(
            total_opportunities=len(apps),
            saved=counts[ApplicationStatus.SAVED],
            not_applied=counts[ApplicationStatus.NOT_APPLIED],
            applied=counts[ApplicationStatus.APPLIED],
            assessment=counts[ApplicationStatus.ASSESSMENT],
            interview=counts[ApplicationStatus.INTERVIEW],
            offer=counts[ApplicationStatus.OFFER],
            rejected=counts[ApplicationStatus.REJECTED],
            withdrawn=counts[ApplicationStatus.WITHDRAWN],
            expired=counts[ApplicationStatus.EXPIRED],
            pending_responses=pending,
        )

    async def _get_owned_orm(
        self, user_id: str, application_id: UUID
    ) -> JobApplication:
        stmt = select(JobApplication).where(
            JobApplication.id == application_id,
            JobApplication.user_id == user_id,
        )
        result = await self.session.execute(stmt)
        app = result.scalar_one_or_none()
        if app is None:
            raise ApplicationNotFoundError(
                f"Application {application_id} not found for user."
            )
        return app

    @staticmethod
    def _apply_filters(
        apps: list[JobApplication], filters: ApplicationFilterParams
    ) -> list[JobApplication]:
        filtered = apps
        if filters.status is not None:
            filtered = [a for a in filtered if a.application_status == filters.status]
        if filters.pending_only:
            filtered = [
                a for a in filtered if a.application_status in PENDING_RESPONSE_STATUSES
            ]
        if filters.not_applied_only:
            filtered = [
                a for a in filtered if a.application_status in NOT_APPLIED_STATUSES
            ]
        if filters.company:
            company_q = filters.company.lower()
            filtered = [a for a in filtered if company_q in a.company_name.lower()]
        if filters.job_title:
            title_q = filters.job_title.lower()
            filtered = [a for a in filtered if title_q in a.job_title.lower()]
        if filters.location:
            loc_q = filters.location.lower()
            filtered = [
                a
                for a in filtered
                if a.job_location and loc_q in a.job_location.lower()
            ]
        if filters.keyword:
            kw_q = filters.keyword.lower()
            filtered = [
                a
                for a in filtered
                if kw_q in a.company_name.lower()
                or kw_q in a.job_title.lower()
                or (a.notes and kw_q in a.notes.lower())
            ]
        return filtered
