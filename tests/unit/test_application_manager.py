"""Unit tests for Phase 3: Job Application Manager Agent, Lifecycle, Intake, Export & JWT Auth."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.agents.application_manager.agent import ApplicationManagerAgent
from app.agents.application_manager.schemas import (
    ApplicationIntent,
    IntentClassificationResult,
)
from app.ai import LLMProvider
from app.applications.export import (
    export_applications_csv,
    export_applications_xlsx,
    sanitize_cell,
)
from app.applications.intake import canonicalize_url, normalize_text
from app.applications.lifecycle import (
    InvalidStatusTransitionError,
    validate_status_transition,
)
from app.applications.schemas import ApplicationResponse
from app.config.settings import get_settings
from app.main import app
from app.models.models import ApplicationStatus, JobApplication

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_jwt(user_id: str, expired: bool = False) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    exp = now - timedelta(minutes=5) if expired else now + timedelta(minutes=30)
    payload = {
        "sub": user_id,
        "exp": exp,
        "iat": now,
    }
    if settings.JWT_ISSUER:
        payload["iss"] = settings.JWT_ISSUER
    if settings.JWT_AUDIENCE:
        payload["aud"] = settings.JWT_AUDIENCE
    secret = settings.JWT_SECRET_KEY or "test-secret-key-at-least-32-bytes-long"
    return jwt.encode(payload, secret, algorithm=settings.JWT_ALGORITHM)


def _make_app_orm(
    user_id: str = "alice",
    company_name: str = "Google",
    job_title: str = "Software Engineer",
    status: ApplicationStatus = ApplicationStatus.SAVED,
) -> JobApplication:
    now = datetime.now(timezone.utc)
    return JobApplication(
        id=uuid4(),
        user_id=user_id,
        job_id=None,
        company_name=company_name,
        job_title=job_title,
        job_location="Remote",
        job_url="https://careers.google.com/jobs/123",
        source="web",
        discovered_at=now,
        application_status=status,
        application_date=None,
        last_status_update=now,
        deadline=None,
        notes=None,
        next_action=None,
        next_action_date=None,
        associated_resume_version_id=None,
        created_at=now,
        updated_at=now,
    )


class MockGeminiProvider(LLMProvider):
    """Deterministic mocked LLMProvider for Application Manager tests."""

    def __init__(self, result: IntentClassificationResult) -> None:
        self._result = result

    @property
    def model_name(self) -> str:
        return "gemini-mock"

    async def generate_text(self, prompt: str, **kwargs: object) -> str:
        return "mock"

    async def generate_structured(
        self, prompt: str, schema: type, **kwargs: object
    ) -> IntentClassificationResult:
        return self._result

    async def generate_with_tools(self, *args: object, **kwargs: object) -> object:
        return None


# ---------------------------------------------------------------------------
# 1. Lifecycle Transition Tests
# ---------------------------------------------------------------------------


def test_valid_status_transitions() -> None:
    validate_status_transition(ApplicationStatus.SAVED, ApplicationStatus.NOT_APPLIED)
    validate_status_transition(ApplicationStatus.SAVED, ApplicationStatus.APPLIED)
    validate_status_transition(ApplicationStatus.APPLIED, ApplicationStatus.INTERVIEW)
    validate_status_transition(ApplicationStatus.INTERVIEW, ApplicationStatus.OFFER)
    validate_status_transition(ApplicationStatus.OFFER, ApplicationStatus.WITHDRAWN)


def test_invalid_status_transition_raises() -> None:
    with pytest.raises(InvalidStatusTransitionError):
        validate_status_transition(
            ApplicationStatus.REJECTED, ApplicationStatus.INTERVIEW
        )

    # Explicit correction is permitted without erasing history
    validate_status_transition(
        ApplicationStatus.REJECTED,
        ApplicationStatus.INTERVIEW,
        allow_correction=True,
    )


# ---------------------------------------------------------------------------
# 2. Intake & Duplicate Normalization Tests
# ---------------------------------------------------------------------------


def test_normalization_helpers() -> None:
    assert normalize_text("Google, Inc. - SWE!") == "google inc swe"
    assert (
        canonicalize_url("HTTPS://Example.com/jobs/123/ ")
        == "https://example.com/jobs/123"
    )


# ---------------------------------------------------------------------------
# 3. Export & Formula Injection Protection Tests
# ---------------------------------------------------------------------------


def test_formula_injection_sanitization() -> None:
    assert sanitize_cell("=CMD('calc')") == "'=CMD('calc')"
    assert sanitize_cell("+1+1") == "'+1+1"
    assert sanitize_cell("-100") == "'-100"
    assert sanitize_cell("@SUM(A1:A2)") == "'@SUM(A1:A2)"
    assert sanitize_cell("Acme Corp") == "Acme Corp"


def test_csv_and_xlsx_export_roundtrip() -> None:
    orm_app = _make_app_orm(company_name="=EVIL()", job_title="Backend Engineer")
    app_resp = ApplicationResponse.model_validate(orm_app)

    csv_bytes = export_applications_csv([app_resp])
    rows = list(csv.reader(io.StringIO(csv_bytes.decode("utf-8"))))
    assert rows[0][0] == "Company"
    assert rows[1][0] == "'=EVIL()"
    assert rows[1][1] == "Backend Engineer"

    xlsx_bytes = export_applications_xlsx([app_resp])
    wb = load_workbook(io.BytesIO(xlsx_bytes))
    ws = wb.active
    assert ws is not None
    assert ws["A1"].value == "Company"
    assert ws["A2"].value == "'=EVIL()"
    assert ws["B2"].value == "Backend Engineer"


# ---------------------------------------------------------------------------
# 4. JWT Authentication Security Tests
# ---------------------------------------------------------------------------


def test_jwt_auth_rejects_forged_header_and_expired_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "test-secret-key-at-least-32-bytes-long")
    get_settings.cache_clear()
    client = TestClient(app)

    # Forged X-User-Id header must be rejected when dev bypass is disabled
    resp = client.get("/api/v1/applications", headers={"X-User-Id": "alice"})
    assert resp.status_code == 401

    # Expired JWT must be rejected
    expired_token = _make_jwt("alice", expired=True)
    resp_exp = client.get(
        "/api/v1/applications",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert resp_exp.status_code == 401


# ---------------------------------------------------------------------------
# 5. Agent Natural-Language Execution Tests (Mocked Gemini + Session)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_agent_portfolio_summary_with_mocked_gemini() -> None:
    mock_session = AsyncMock()
    mock_session.add = MagicMock()
    mock_exec_result = MagicMock()
    mock_exec_result.scalars.return_value.all.return_value = [
        _make_app_orm(status=ApplicationStatus.APPLIED),
        _make_app_orm(company_name="Acme", status=ApplicationStatus.INTERVIEW),
    ]
    mock_session.execute.return_value = mock_exec_result

    provider = MockGeminiProvider(
        IntentClassificationResult(intent=ApplicationIntent.GET_APPLICATION_SUMMARY)
    )
    agent = ApplicationManagerAgent(session=mock_session, llm_provider=provider)

    res = await agent.handle_message(
        user_id="alice",
        user_permissions={"applications:read", "applications:write"},
        message="Give me a summary of my applications",
    )

    assert res.intent == ApplicationIntent.GET_APPLICATION_SUMMARY.value
    assert res.tool_used == "get_application_summary"
    assert res.verified is True
    assert res.summary is not None
    assert res.summary.total_opportunities == 2
    assert res.summary.applied == 1
    assert res.summary.interview == 1


@pytest.mark.asyncio
async def test_agent_requests_clarification_when_ambiguous() -> None:
    mock_session = AsyncMock()
    mock_session.add = MagicMock()
    provider = MockGeminiProvider(
        IntentClassificationResult(
            intent=ApplicationIntent.CLARIFY_REQUEST,
            clarification_question="Which company did you apply to?",
        )
    )
    agent = ApplicationManagerAgent(session=mock_session, llm_provider=provider)

    res = await agent.handle_message(
        user_id="alice",
        user_permissions={"applications:read"},
        message="Update it",
    )

    assert res.clarification_needed is True
    assert res.status == "WAITING_FOR_INPUT"
    assert "Which company" in res.reply
