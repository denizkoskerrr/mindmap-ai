"""Create the normalized initial learning schema."""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20261221_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create all initial domain tables, constraints, and indexes."""
    uuid_type = postgresql.UUID(as_uuid=True)

    op.create_table(
        "subjects",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("code", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "users",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(320), unique=True),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_table(
        "topics",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "subject_id",
            uuid_type,
            sa.ForeignKey("subjects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("parent_id", uuid_type, sa.ForeignKey("topics.id", ondelete="SET NULL")),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("subject_id", "code", name="uq_topic_subject_code"),
    )
    op.create_table(
        "questions",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "subject_id",
            uuid_type,
            sa.ForeignKey("subjects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.String(96), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("difficulty", sa.Float(), nullable=False),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "difficulty >= 0 AND difficulty <= 1", name="ck_question_difficulty_range"
        ),
        sa.UniqueConstraint("subject_id", "code", name="uq_question_subject_code"),
    )
    op.create_table(
        "question_topics",
        sa.Column(
            "question_id",
            uuid_type,
            sa.ForeignKey("questions.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "topic_id", uuid_type, sa.ForeignKey("topics.id", ondelete="CASCADE"), primary_key=True
        ),
    )
    op.create_table(
        "study_sessions",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "user_id", uuid_type, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "student_responses",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "study_session_id",
            uuid_type,
            sa.ForeignKey("study_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "question_id",
            uuid_type,
            sa.ForeignKey("questions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("is_correct", sa.Boolean(), nullable=False),
        sa.Column("response_time_ms", sa.Integer(), nullable=False),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False),
        sa.CheckConstraint("response_time_ms >= 0", name="ck_response_time_nonnegative"),
    )
    op.create_index(
        "ix_student_responses_session_time",
        "student_responses",
        ["study_session_id", "responded_at"],
    )
    op.create_table(
        "knowledge_states",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "user_id", uuid_type, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "topic_id", uuid_type, sa.ForeignKey("topics.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("mastery_probability", sa.Float(), nullable=False),
        sa.Column("estimated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("method", sa.String(80), nullable=False),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "mastery_probability >= 0 AND mastery_probability <= 1",
            name="ck_mastery_probability_range",
        ),
    )
    op.create_index(
        "ix_knowledge_states_user_topic_time",
        "knowledge_states",
        ["user_id", "topic_id", "estimated_at"],
    )


def downgrade() -> None:
    """Drop initial domain tables and indexes in dependency order."""
    op.drop_index("ix_knowledge_states_user_topic_time", table_name="knowledge_states")
    op.drop_table("knowledge_states")
    op.drop_index("ix_student_responses_session_time", table_name="student_responses")
    op.drop_table("student_responses")
    op.drop_table("study_sessions")
    op.drop_table("question_topics")
    op.drop_table("questions")
    op.drop_table("topics")
    op.drop_table("users")
    op.drop_table("subjects")
