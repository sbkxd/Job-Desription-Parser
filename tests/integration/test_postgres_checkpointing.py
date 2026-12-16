"""PostgreSQL persistence & restart-recovery integration tests for Landr.

Skipped automatically unless RUN_POSTGRES_INTEGRATION_TESTS=true is set with a
live PostgreSQL database configured via DB_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASSWORD.
"""

import asyncio
import os
import sys
import uuid

import pytest

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from app.orchestration.checkpoints.postgres_checkpointer import (
    PostgresCheckpointerManager,
)
from app.orchestration.services.landr_service import LandrOrchestratorService
from app.orchestration.state.landr_state import TaskType

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_POSTGRES_INTEGRATION_TESTS", "").lower() != "true",
    reason="Live PostgreSQL integration test requires RUN_POSTGRES_INTEGRATION_TESTS=true.",
)


@pytest.mark.asyncio
async def test_postgres_checkpoint_persistence_across_restart() -> None:
    from app.database.session import async_session_maker

    thread_id = f"pg-restart-{uuid.uuid4()}"

    # Process 1: start workflow and pause at interrupt()
    mgr1 = PostgresCheckpointerManager()
    saver1 = await mgr1.initialize(setup_tables=True)
    try:
        async with async_session_maker() as session:
            svc1 = LandrOrchestratorService(session=session, checkpointer=saver1)
            started = await svc1.start_workflow(
                user_id="pg-user",
                user_request="Verify Postgres restart recovery",
                task_type=TaskType.INFRASTRUCTURE_DEMO,
                thread_id=thread_id,
            )
            await session.commit()
            assert started.pending_approval is not None
            approval_id = started.pending_approval.id
    finally:
        await mgr1.close()

    # Process 2 (simulated restart): new checkpointer pool resumes from PostgreSQL
    mgr2 = PostgresCheckpointerManager()
    saver2 = await mgr2.initialize(setup_tables=False)
    try:
        async with async_session_maker() as session:
            svc2 = LandrOrchestratorService(session=session, checkpointer=saver2)
            resumed = await svc2.respond_and_resume(
                approval_id=approval_id,
                user_id="pg-user",
                approved=True,
                comments="Resumed after simulated restart",
            )
            await session.commit()
            assert resumed.result_summary is not None
            assert resumed.result_summary["outcome"] == "approved_and_completed"
    finally:
        await mgr2.close()
