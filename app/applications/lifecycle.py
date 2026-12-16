"""Application status lifecycle rules and validation."""

from __future__ import annotations

from app.models.models import ApplicationStatus

# Explicit directed transition map: current_status -> allowed next statuses.
VALID_STATUS_TRANSITIONS: dict[ApplicationStatus, set[ApplicationStatus]] = {
    ApplicationStatus.SAVED: {
        ApplicationStatus.NOT_APPLIED,
        ApplicationStatus.APPLIED,
        ApplicationStatus.ASSESSMENT,
        ApplicationStatus.INTERVIEW,
        ApplicationStatus.OFFER,
        ApplicationStatus.REJECTED,
        ApplicationStatus.WITHDRAWN,
        ApplicationStatus.EXPIRED,
    },
    ApplicationStatus.NOT_APPLIED: {
        ApplicationStatus.APPLIED,
        ApplicationStatus.WITHDRAWN,
        ApplicationStatus.EXPIRED,
    },
    ApplicationStatus.APPLIED: {
        ApplicationStatus.ASSESSMENT,
        ApplicationStatus.INTERVIEW,
        ApplicationStatus.OFFER,
        ApplicationStatus.REJECTED,
        ApplicationStatus.WITHDRAWN,
        ApplicationStatus.EXPIRED,
    },
    ApplicationStatus.ASSESSMENT: {
        ApplicationStatus.INTERVIEW,
        ApplicationStatus.OFFER,
        ApplicationStatus.REJECTED,
        ApplicationStatus.WITHDRAWN,
        ApplicationStatus.EXPIRED,
    },
    ApplicationStatus.INTERVIEW: {
        ApplicationStatus.OFFER,
        ApplicationStatus.REJECTED,
        ApplicationStatus.WITHDRAWN,
        ApplicationStatus.EXPIRED,
    },
    ApplicationStatus.OFFER: {
        ApplicationStatus.WITHDRAWN,
        ApplicationStatus.REJECTED,
        ApplicationStatus.EXPIRED,
    },
    ApplicationStatus.REJECTED: set(),
    ApplicationStatus.WITHDRAWN: set(),
    ApplicationStatus.EXPIRED: set(),
}

# Statuses representing active applications awaiting an employer response.
PENDING_RESPONSE_STATUSES: set[ApplicationStatus] = {
    ApplicationStatus.APPLIED,
    ApplicationStatus.ASSESSMENT,
    ApplicationStatus.INTERVIEW,
}

# Statuses representing opportunities not yet applied to.
NOT_APPLIED_STATUSES: set[ApplicationStatus] = {
    ApplicationStatus.SAVED,
    ApplicationStatus.NOT_APPLIED,
}


class InvalidStatusTransitionError(ValueError):
    """Raised when a requested application status transition is not permitted."""

    def __init__(
        self,
        current_status: ApplicationStatus,
        target_status: ApplicationStatus,
    ) -> None:
        self.current_status = current_status
        self.target_status = target_status
        allowed = sorted(
            s.value for s in VALID_STATUS_TRANSITIONS.get(current_status, set())
        )
        allowed_str = ", ".join(allowed) if allowed else "none (terminal status)"
        super().__init__(
            f"Cannot transition application from '{current_status.value}' to "
            f"'{target_status.value}'. Allowed transitions: {allowed_str}."
        )


def validate_status_transition(
    current_status: ApplicationStatus,
    target_status: ApplicationStatus,
    *,
    allow_correction: bool = False,
) -> None:
    """Validate whether transitioning from current_status to target_status is allowed.

    If allow_correction is True, any distinct status is permitted so users can
    explicitly record a correction event without erasing history.
    """
    if current_status == target_status:
        return
    if allow_correction:
        return
    allowed = VALID_STATUS_TRANSITIONS.get(current_status, set())
    if target_status not in allowed:
        raise InvalidStatusTransitionError(current_status, target_status)
