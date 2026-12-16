"""add_agent_orchestration_models

Revision ID: c2d3e4f5a6b7
Revises: 91c8b91e6e90
Create Date: 2026-12-16 13:20:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c2d3e4f5a6b7"
down_revision: Union[str, Sequence[str], None] = "91c8b91e6e90"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

agent_execution_status = sa.Enum(
    "PENDING",
    "RUNNING",
    "WAITING_FOR_APPROVAL",
    "WAITING_FOR_INPUT",
    "COMPLETED",
    "FAILED",
    "CANCELLED",
    name="agentexecutionstatus",
)

human_approval_status = sa.Enum(
    "PENDING",
    "APPROVED",
    "REJECTED",
    "EXPIRED",
    "CANCELLED",
    name="humanapprovalstatus",
)


def upgrade() -> None:
    """Create Phase 2 Landr agent orchestration persistence tables."""
    op.create_table(
        "agent_executions",
        sa.Column("id", sa.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", sa.String(256), nullable=False),
        sa.Column("thread_id", sa.String(256), nullable=False),
        sa.Column(
            "parent_execution_id",
            sa.UUID(as_uuid=True),
            sa.ForeignKey("agent_executions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("agent_name", sa.String(128), nullable=False),
        sa.Column("task_type", sa.String(128), nullable=False),
        sa.Column("input_summary", sa.Text(), nullable=True),
        sa.Column(
            "status",
            agent_execution_status,
            nullable=False,
            server_default="PENDING",
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Float(), nullable=True),
        sa.Column("model_identifier", sa.String(128), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("result_summary", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_agent_executions_user_id", "agent_executions", ["user_id"])
    op.create_index("ix_agent_executions_thread_id", "agent_executions", ["thread_id"])
    op.create_index("ix_agent_executions_status", "agent_executions", ["status"])
    op.create_index(
        "ix_agent_executions_created_at", "agent_executions", ["created_at"]
    )

    op.create_table(
        "agent_audit_events",
        sa.Column("id", sa.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "execution_id",
            sa.UUID(as_uuid=True),
            sa.ForeignKey("agent_executions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("thread_id", sa.String(256), nullable=False),
        sa.Column("event_type", sa.String(128), nullable=False),
        sa.Column("agent_name", sa.String(128), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("event_metadata", sa.JSON(), nullable=True),
        sa.Column(
            "timestamp",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index(
        "ix_agent_audit_events_execution_id", "agent_audit_events", ["execution_id"]
    )
    op.create_index(
        "ix_agent_audit_events_thread_id", "agent_audit_events", ["thread_id"]
    )
    op.create_index(
        "ix_agent_audit_events_event_type", "agent_audit_events", ["event_type"]
    )
    op.create_index(
        "ix_agent_audit_events_timestamp", "agent_audit_events", ["timestamp"]
    )

    op.create_table(
        "human_approvals",
        sa.Column("id", sa.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "execution_id",
            sa.UUID(as_uuid=True),
            sa.ForeignKey("agent_executions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", sa.String(256), nullable=False),
        sa.Column("thread_id", sa.String(256), nullable=False),
        sa.Column("approval_type", sa.String(128), nullable=False),
        sa.Column("requested_action", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("context_summary", sa.JSON(), nullable=True),
        sa.Column(
            "status",
            human_approval_status,
            nullable=False,
            server_default="PENDING",
        ),
        sa.Column(
            "requested_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("responding_user_id", sa.String(256), nullable=True),
        sa.Column("user_comments", sa.Text(), nullable=True),
    )
    op.create_index(
        "ix_human_approvals_execution_id", "human_approvals", ["execution_id"]
    )
    op.create_index("ix_human_approvals_user_id", "human_approvals", ["user_id"])
    op.create_index("ix_human_approvals_thread_id", "human_approvals", ["thread_id"])
    op.create_index("ix_human_approvals_status", "human_approvals", ["status"])

    op.create_table(
        "tool_executions",
        sa.Column("id", sa.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "execution_id",
            sa.UUID(as_uuid=True),
            sa.ForeignKey("agent_executions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("thread_id", sa.String(256), nullable=False),
        sa.Column("tool_name", sa.String(128), nullable=False),
        sa.Column("input_summary", sa.JSON(), nullable=True),
        sa.Column("output_summary", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(64), nullable=False, server_default="started"),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Float(), nullable=True),
        sa.Column("error_summary", sa.Text(), nullable=True),
    )
    op.create_index(
        "ix_tool_executions_execution_id", "tool_executions", ["execution_id"]
    )
    op.create_index("ix_tool_executions_thread_id", "tool_executions", ["thread_id"])
    op.create_index("ix_tool_executions_tool_name", "tool_executions", ["tool_name"])
    op.create_index("ix_tool_executions_started_at", "tool_executions", ["started_at"])


def downgrade() -> None:
    """Drop Phase 2 Landr agent orchestration persistence tables."""
    op.drop_index("ix_tool_executions_started_at", table_name="tool_executions")
    op.drop_index("ix_tool_executions_tool_name", table_name="tool_executions")
    op.drop_index("ix_tool_executions_thread_id", table_name="tool_executions")
    op.drop_index("ix_tool_executions_execution_id", table_name="tool_executions")
    op.drop_table("tool_executions")

    op.drop_index("ix_human_approvals_status", table_name="human_approvals")
    op.drop_index("ix_human_approvals_thread_id", table_name="human_approvals")
    op.drop_index("ix_human_approvals_user_id", table_name="human_approvals")
    op.drop_index("ix_human_approvals_execution_id", table_name="human_approvals")
    op.drop_table("human_approvals")

    op.drop_index("ix_agent_audit_events_timestamp", table_name="agent_audit_events")
    op.drop_index("ix_agent_audit_events_event_type", table_name="agent_audit_events")
    op.drop_index("ix_agent_audit_events_thread_id", table_name="agent_audit_events")
    op.drop_index("ix_agent_audit_events_execution_id", table_name="agent_audit_events")
    op.drop_table("agent_audit_events")

    op.drop_index("ix_agent_executions_created_at", table_name="agent_executions")
    op.drop_index("ix_agent_executions_status", table_name="agent_executions")
    op.drop_index("ix_agent_executions_thread_id", table_name="agent_executions")
    op.drop_index("ix_agent_executions_user_id", table_name="agent_executions")
    op.drop_table("agent_executions")

    human_approval_status.drop(op.get_bind(), checkfirst=True)
    agent_execution_status.drop(op.get_bind(), checkfirst=True)
