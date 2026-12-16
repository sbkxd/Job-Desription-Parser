"""Unit and security tests for Phase 2 Landr agent infrastructure."""

import asyncio
import importlib.util
import os
import uuid
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, ValidationError

from app.database.session import get_db_session
from app.main import app
from app.models.models import (
    AgentAuditEvent,
    AgentExecution,
    AgentExecutionStatus,
    HumanApproval,
    HumanApprovalStatus,
    ToolExecution,
)
from app.orchestration.approvals.service import (
    ApprovalNotFoundError,
    ApprovalPermissionError,
    ApprovalService,
    ApprovalStateError,
)
from app.orchestration.checkpoints.postgres_checkpointer import (
    create_unit_test_checkpointer,
)
from app.orchestration.services.landr_service import LandrOrchestratorService
from app.orchestration.state.landr_state import (
    ApprovalType,
    ExecutionStatus,
    LandrStateModel,
    TaskType,
    append_list,
    merge_dict,
    redact_sensitive_data,
)
from app.orchestration.tools import (
    CentralToolRegistry,
    ToolCategory,
    ToolDefinition,
    ToolPermissionError,
    ToolTimeoutError,
    ToolValidationError,
    build_default_tool_registry,
)


def _make_mock_session() -> MagicMock:
    """Create a lightweight AsyncSession mock supporting add/flush/get/execute."""
    store: dict[tuple[type[Any], uuid.UUID], Any] = {}

    session = MagicMock()

    def _add(obj: Any) -> None:
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        now = datetime.now(timezone.utc)
        if hasattr(obj, "created_at") and getattr(obj, "created_at", None) is None:
            obj.created_at = now
        if hasattr(obj, "requested_at") and getattr(obj, "requested_at", None) is None:
            obj.requested_at = now
        if hasattr(obj, "timestamp") and getattr(obj, "timestamp", None) is None:
            obj.timestamp = now
        store[(type(obj), obj.id)] = obj

    async def _get(model_cls: type[Any], pk: uuid.UUID) -> Any:
        return store.get((model_cls, pk))

    async def _execute(stmt: Any) -> MagicMock:
        res = MagicMock()
        all_objs = list(store.values())
        execs = [o for o in all_objs if isinstance(o, AgentExecution)]
        res.scalars.return_value.first.return_value = execs[-1] if execs else None
        res.scalars.return_value.all.return_value = all_objs
        return res

    session.add = MagicMock(side_effect=_add)
    session.flush = AsyncMock()
    session.get = AsyncMock(side_effect=_get)
    session.execute = AsyncMock(side_effect=_execute)
    session._store = store
    return session


# ---------------------------------------------------------------------------
# 1. Shared State & Redaction Tests
# ---------------------------------------------------------------------------


def test_landr_state_model_valid_and_serialization() -> None:
    model = LandrStateModel(
        thread_id="thread-1",
        run_id="run-1",
        user_id="user-1",
        user_request="Run infrastructure demo",
        task_type=TaskType.INFRASTRUCTURE_DEMO,
    )
    graph_state = model.to_graph_state()
    assert graph_state["thread_id"] == "thread-1"
    assert graph_state["execution_status"] == ExecutionStatus.PENDING.value

    restored = LandrStateModel.from_graph_state(dict(graph_state))
    assert restored.thread_id == "thread-1"
    assert restored.task_type == TaskType.INFRASTRUCTURE_DEMO


def test_landr_state_invalid_field_rejection() -> None:
    with pytest.raises(ValidationError):
        LandrStateModel(
            thread_id="",
            run_id="run-1",
            user_id="user-1",
            user_request="Valid",
        )


def test_landr_state_reducers() -> None:
    assert append_list(["a"], ["b", "c"]) == ["a", "b", "c"]
    assert append_list(None, ["x"]) == ["x"]
    assert merge_dict({"a": 1}, {"b": 2}) == {"a": 1, "b": 2}


def test_sensitive_data_redaction() -> None:
    raw = {
        "gemini_api_key": "secret-key-123",
        "password": "my-password",
        "full_resume_text": "John Doe confidential resume...",
        "safe_field": "x" * 300,
    }
    redacted = redact_sensitive_data(raw)
    assert redacted["gemini_api_key"] == "[REDACTED]"
    assert redacted["password"] == "[REDACTED]"
    assert redacted["full_resume_text"] == "[REDACTED]"
    assert "[truncated" in redacted["safe_field"]


# ---------------------------------------------------------------------------
# 2. Central Tool Registry Tests
# ---------------------------------------------------------------------------


class _SampleIn(BaseModel):
    value: int


class _SampleOut(BaseModel):
    doubled: int


@pytest.mark.asyncio
async def test_tool_registry_registration_validation_and_permissions() -> None:
    registry = CentralToolRegistry()

    def _ok_handler(inp: BaseModel) -> BaseModel:
        assert isinstance(inp, _SampleIn)
        return _SampleOut(doubled=inp.value * 2)

    tool = ToolDefinition(
        name="double_num",
        description="Doubles an integer",
        category=ToolCategory.INFRASTRUCTURE,
        input_schema=_SampleIn,
        output_schema=_SampleOut,
        handler=_ok_handler,
        required_permissions={"tools:double"},
    )
    registry.register(tool)

    # Duplicate rejection
    with pytest.raises(ValueError, match="Duplicate"):
        registry.register(tool)

    # Permission check
    with pytest.raises(ToolPermissionError):
        await registry.execute("double_num", {"value": 3}, user_permissions=set())

    # Input validation failure
    with pytest.raises(ToolValidationError):
        await registry.execute(
            "double_num",
            {"value": "not-an-int"},
            user_permissions={"tools:double"},
        )

    # Success & idempotency
    res1 = await registry.execute(
        "double_num",
        {"value": 4},
        user_permissions={"tools:double"},
        thread_id="t1",
    )
    res2 = await registry.execute(
        "double_num",
        {"value": 4},
        user_permissions={"tools:double"},
        thread_id="t1",
    )
    assert res1.success is True
    assert res1.summary == {"doubled": 8}
    assert res2 == res1


@pytest.mark.asyncio
async def test_tool_registry_timeout_and_bad_output() -> None:
    registry = CentralToolRegistry()

    async def _slow_handler(inp: BaseModel) -> BaseModel:
        await asyncio.sleep(0.2)
        return _SampleOut(doubled=1)

    def _bad_out_handler(inp: BaseModel) -> Any:
        return {"wrong_key": "bad"}

    registry.register(
        ToolDefinition(
            name="slow_tool",
            description="Times out",
            category=ToolCategory.INFRASTRUCTURE,
            input_schema=_SampleIn,
            output_schema=_SampleOut,
            handler=_slow_handler,
            timeout_seconds=0.05,
        )
    )
    registry.register(
        ToolDefinition(
            name="bad_out_tool",
            description="Invalid output",
            category=ToolCategory.INFRASTRUCTURE,
            input_schema=_SampleIn,
            output_schema=_SampleOut,
            handler=_bad_out_handler,
        )
    )

    with pytest.raises(ToolTimeoutError):
        await registry.execute("slow_tool", {"value": 1})

    with pytest.raises(ToolValidationError):
        await registry.execute("bad_out_tool", {"value": 1})


# ---------------------------------------------------------------------------
# 3. Database Models & Alembic Migration Tests
# ---------------------------------------------------------------------------


def test_phase2_models_and_alembic_migration() -> None:
    exec_id = uuid.uuid4()
    ex = AgentExecution(
        id=exec_id,
        user_id="user-1",
        thread_id="thread-1",
        agent_name="landr_orchestrator",
        task_type="infrastructure_demo",
        status=AgentExecutionStatus.RUNNING,
    )
    ev = AgentAuditEvent(
        execution_id=exec_id,
        thread_id="thread-1",
        event_type="workflow_started",
        agent_name="landr_orchestrator",
        description="Started",
    )
    ap = HumanApproval(
        execution_id=exec_id,
        user_id="user-1",
        thread_id="thread-1",
        approval_type=ApprovalType.EXTERNAL_ACTION_APPROVAL.value,
        requested_action="Demo",
        reason="Verification",
        status=HumanApprovalStatus.PENDING,
    )
    te = ToolExecution(
        execution_id=exec_id,
        thread_id="thread-1",
        tool_name="echo_diagnostic",
        status="completed",
    )
    assert ex.status == AgentExecutionStatus.RUNNING
    assert ev.execution_id == exec_id
    assert ap.status == HumanApprovalStatus.PENDING
    assert te.tool_name == "echo_diagnostic"

    mig_path = os.path.join(
        os.path.dirname(__file__),
        "..",
        "..",
        "alembic",
        "versions",
        "c2d3e4f5a6b7_add_agent_orchestration_models.py",
    )
    spec = importlib.util.spec_from_file_location("phase2_mig", mig_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.revision == "c2d3e4f5a6b7"
    assert mod.down_revision == "91c8b91e6e90"


# ---------------------------------------------------------------------------
# 4. LangGraph Interrupt, Approval, Rejection, Gemini Injection & Security
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_landr_orchestrator_interrupt_approve_and_reject() -> None:
    # 1. Approval path
    session = _make_mock_session()
    service = LandrOrchestratorService(
        session=session,
        checkpointer=create_unit_test_checkpointer(),
        tool_registry=build_default_tool_registry(),
    )

    started = await service.start_workflow(
        user_id="alice",
        user_request="Verify Landr infrastructure",
        task_type=TaskType.INFRASTRUCTURE_DEMO,
        thread_id="thread-approve-1",
    )
    assert started.status == AgentExecutionStatus.WAITING_FOR_APPROVAL.value
    assert started.pending_approval is not None

    resumed = await service.respond_and_resume(
        approval_id=started.pending_approval.id,
        user_id="alice",
        approved=True,
        comments="Looks good",
    )
    assert resumed.status == AgentExecutionStatus.COMPLETED.value
    assert resumed.result_summary is not None
    assert resumed.result_summary["outcome"] == "approved_and_completed"

    # 2. Rejection path
    started_rej = await service.start_workflow(
        user_id="alice",
        user_request="Verify rejection path",
        task_type=TaskType.INFRASTRUCTURE_DEMO,
        thread_id="thread-reject-1",
    )
    assert started_rej.pending_approval is not None

    rejected = await service.respond_and_resume(
        approval_id=started_rej.pending_approval.id,
        user_id="alice",
        approved=False,
        comments="Denied in test",
    )
    assert rejected.status == AgentExecutionStatus.CANCELLED.value
    assert rejected.result_summary is not None
    assert rejected.result_summary["outcome"] == "rejected_by_human"


@pytest.mark.asyncio
async def test_landr_orchestrator_with_mocked_gemini_provider() -> None:
    mock_llm = MagicMock()
    mock_llm.generate_structured = AsyncMock(
        side_effect=RuntimeError("Simulated provider outage")
    )
    session = _make_mock_session()
    service = LandrOrchestratorService(
        session=session,
        checkpointer=create_unit_test_checkpointer(),
        llm_provider=mock_llm,
    )

    # TaskType.GENERAL triggers optional llm_provider; provider outage recovers deterministically
    res = await service.start_workflow(
        user_id="alice",
        user_request="Run general diagnostics",
        task_type=TaskType.GENERAL,
        thread_id="thread-llm-fallback",
    )
    assert res.status == AgentExecutionStatus.WAITING_FOR_APPROVAL.value
    mock_llm.generate_structured.assert_awaited_once()


@pytest.mark.asyncio
async def test_approval_security_and_stale_checks() -> None:
    session = _make_mock_session()
    ex_id = uuid.uuid4()
    ex = AgentExecution(
        id=ex_id,
        user_id="alice",
        thread_id="thread-sec",
        agent_name="landr_orchestrator",
        task_type="infrastructure_demo",
        status=AgentExecutionStatus.WAITING_FOR_APPROVAL,
    )
    session.add(ex)

    svc = ApprovalService(session)
    approval = await svc.create_approval_request(
        execution_id=ex_id,
        user_id="alice",
        thread_id="thread-sec",
        approval_type=ApprovalType.EXTERNAL_ACTION_APPROVAL,
        requested_action="Sample action",
        reason="Security check",
    )

    # Cross-user denial
    with pytest.raises(ApprovalPermissionError):
        await svc.respond_to_approval(
            approval.id, responding_user_id="bob", approved=True
        )

    # Invalid approval ID
    with pytest.raises(ApprovalNotFoundError):
        await svc.respond_to_approval(
            uuid.uuid4(), responding_user_id="alice", approved=True
        )

    # Valid approval
    approved = await svc.respond_to_approval(
        approval.id, responding_user_id="alice", approved=True
    )
    assert approved.status == HumanApprovalStatus.APPROVED

    # Duplicate / stale response rejected
    with pytest.raises(ApprovalStateError, match="no longer pending"):
        await svc.respond_to_approval(
            approval.id, responding_user_id="alice", approved=True
        )


def test_orchestration_api_auth_and_checkpointer_guard() -> None:
    client = TestClient(app)

    # Unauthenticated request -> 401
    unauth = client.post(
        "/api/v1/orchestration/workflows/start",
        json={"user_request": "test"},
    )
    assert unauth.status_code == 401

    # Authenticated request with mock DB when Postgres checkpointer is unavailable -> 503
    mock_db = _make_mock_session()
    app.dependency_overrides[get_db_session] = lambda: mock_db
    try:
        import os
        from datetime import datetime, timedelta, timezone

        import jwt as pyjwt

        from app.config.settings import get_settings

        os.environ["JWT_SECRET_KEY"] = "test-secret-key-at-least-32-bytes-long"
        get_settings.cache_clear()
        settings = get_settings()
        token = pyjwt.encode(
            {"sub": "alice", "exp": datetime.now(timezone.utc) + timedelta(minutes=10)},
            settings.JWT_SECRET_KEY,
            algorithm=settings.JWT_ALGORITHM,
        )
        app.state.checkpointer_manager = None
        resp = client.post(
            "/api/v1/orchestration/workflows/start",
            headers={"Authorization": f"Bearer {token}"},
            json={"user_request": "test"},
        )
        assert resp.status_code == 503
    finally:
        app.dependency_overrides.clear()
