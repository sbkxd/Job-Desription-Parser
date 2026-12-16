"""add_job_application_models

Revision ID: d3e4f5a6b7c8
Revises: c2d3e4f5a6b7
Create Date: 2026-12-16 13:30:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "d3e4f5a6b7c8"
down_revision: Union[str, Sequence[str], None] = "c2d3e4f5a6b7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

application_status = sa.Enum(
    "SAVED",
    "NOT_APPLIED",
    "APPLIED",
    "ASSESSMENT",
    "INTERVIEW",
    "OFFER",
    "REJECTED",
    "WITHDRAWN",
    "EXPIRED",
    name="applicationstatus",
)


def upgrade() -> None:
    """Create job_applications and application_status_events tables."""
    op.create_table(
        "job_applications",
        sa.Column("id", sa.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", sa.String(256), nullable=False),
        sa.Column(
            "job_id",
            sa.UUID(as_uuid=True),
            sa.ForeignKey("jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("company_name", sa.String(256), nullable=True),
        sa.Column("job_title", sa.String(512), nullable=True),
        sa.Column("job_location", sa.String(256), nullable=True),
        sa.Column("job_url", sa.Text(), nullable=True),
        sa.Column("source", sa.String(128), nullable=True),
        sa.Column(
            "discovered_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "application_status",
            application_status,
            nullable=False,
            server_default="SAVED",
        ),
        sa.Column("application_date", sa.Date(), nullable=True),
        sa.Column(
            "last_status_update",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("deadline", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("next_action", sa.String(512), nullable=True),
        sa.Column("next_action_date", sa.Date(), nullable=True),
        sa.Column("associated_resume_version_id", sa.UUID(as_uuid=True), nullable=True),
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
        sa.UniqueConstraint("user_id", "job_id", name="uq_job_applications_user_job"),
    )
    op.create_index("ix_job_applications_user_id", "job_applications", ["user_id"])
    op.create_index("ix_job_applications_job_id", "job_applications", ["job_id"])
    op.create_index(
        "ix_job_applications_status", "job_applications", ["application_status"]
    )
    op.create_index(
        "ix_job_applications_discovered_at", "job_applications", ["discovered_at"]
    )

    op.create_table(
        "application_status_events",
        sa.Column("id", sa.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "job_application_id",
            sa.UUID(as_uuid=True),
            sa.ForeignKey("job_applications.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("previous_status", application_status, nullable=True),
        sa.Column("new_status", application_status, nullable=False),
        sa.Column(
            "event_timestamp",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("update_source", sa.String(64), nullable=False),
        sa.Column("actor", sa.String(256), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "execution_id",
            sa.UUID(as_uuid=True),
            sa.ForeignKey("agent_executions.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_application_status_events_app_id",
        "application_status_events",
        ["job_application_id"],
    )
    op.create_index(
        "ix_application_status_events_timestamp",
        "application_status_events",
        ["event_timestamp"],
    )


def downgrade() -> None:
    """Drop job_applications and application_status_events tables."""
    op.drop_index(
        "ix_application_status_events_timestamp", table_name="application_status_events"
    )
    op.drop_index(
        "ix_application_status_events_app_id", table_name="application_status_events"
    )
    op.drop_table("application_status_events")

    op.drop_index("ix_job_applications_discovered_at", table_name="job_applications")
    op.drop_index("ix_job_applications_status", table_name="job_applications")
    op.drop_index("ix_job_applications_job_id", table_name="job_applications")
    op.drop_index("ix_job_applications_user_id", table_name="job_applications")
    op.drop_table("job_applications")
    application_status.drop(op.get_bind(), checkfirst=True)
