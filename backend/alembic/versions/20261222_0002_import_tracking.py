"""Add dataset provenance, external identity, and response import lineage."""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20261222_0002"
down_revision: str | None = "20261221_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create import-tracking tables and nullable lineage for existing responses."""
    uuid_type = postgresql.UUID(as_uuid=True)

    op.create_table(
        "datasets",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("dataset_key", sa.String(120), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("source", sa.String(500), nullable=False),
        sa.Column("license", sa.String(200), nullable=False),
        sa.Column("source_version", sa.String(80), nullable=False),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("dataset_key", name="uq_datasets_dataset_key"),
    )
    op.create_table(
        "dataset_imports",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "dataset_id",
            uuid_type,
            sa.ForeignKey("datasets.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("processed_sha256", sa.String(64), nullable=False),
        sa.Column("processing_version", sa.String(80), nullable=False),
        sa.Column("manifest_snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("source_row_count", sa.Integer(), nullable=False),
        sa.Column("response_row_count", sa.Integer(), nullable=False),
        sa.Column(
            "imported_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "length(source_sha256) = 64", name="ck_dataset_import_source_sha256_length"
        ),
        sa.CheckConstraint(
            "length(processed_sha256) = 64", name="ck_dataset_import_processed_sha256_length"
        ),
        sa.CheckConstraint(
            "source_row_count >= 0", name="ck_dataset_import_source_rows_nonnegative"
        ),
        sa.CheckConstraint(
            "response_row_count >= 0", name="ck_dataset_import_response_rows_nonnegative"
        ),
        sa.UniqueConstraint(
            "dataset_id",
            "processed_sha256",
            "processing_version",
            name="uq_dataset_import_processed_content",
        ),
    )
    op.create_index(
        "ix_dataset_imports_dataset_imported_at",
        "dataset_imports",
        ["dataset_id", "imported_at"],
    )
    op.create_table(
        "external_identities",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column(
            "dataset_id",
            uuid_type,
            sa.ForeignKey("datasets.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("entity_type", sa.String(32), nullable=False),
        sa.Column("external_id", sa.String(120), nullable=False),
        sa.Column("internal_id", uuid_type, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "entity_type IN ('subject', 'topic', 'question', 'student', 'session')",
            name="ck_external_identities_entity_type",
        ),
        sa.CheckConstraint(
            "length(external_id) > 0", name="ck_external_identities_external_id_nonempty"
        ),
        sa.UniqueConstraint(
            "dataset_id",
            "entity_type",
            "external_id",
            name="uq_external_identity_dataset_external",
        ),
        sa.UniqueConstraint(
            "dataset_id",
            "entity_type",
            "internal_id",
            name="uq_external_identity_dataset_internal",
        ),
    )

    op.add_column("student_responses", sa.Column("dataset_import_id", uuid_type, nullable=True))
    op.add_column("student_responses", sa.Column("source_row_number", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_student_responses_dataset_import_id_dataset_imports",
        "student_responses",
        "dataset_imports",
        ["dataset_import_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_student_responses_source_row_positive",
        "student_responses",
        "source_row_number IS NULL OR source_row_number > 0",
    )
    op.create_check_constraint(
        "ck_student_responses_import_lineage_pair",
        "student_responses",
        "(dataset_import_id IS NULL AND source_row_number IS NULL) "
        "OR (dataset_import_id IS NOT NULL AND source_row_number IS NOT NULL)",
    )
    op.create_unique_constraint(
        "uq_student_responses_import_row",
        "student_responses",
        ["dataset_import_id", "source_row_number"],
    )


def downgrade() -> None:
    """Remove only the new import lineage and tracking tables."""
    op.drop_constraint("uq_student_responses_import_row", "student_responses", type_="unique")
    op.drop_constraint(
        "ck_student_responses_import_lineage_pair", "student_responses", type_="check"
    )
    op.drop_constraint(
        "ck_student_responses_source_row_positive", "student_responses", type_="check"
    )
    op.drop_constraint(
        "fk_student_responses_dataset_import_id_dataset_imports",
        "student_responses",
        type_="foreignkey",
    )
    op.drop_column("student_responses", "source_row_number")
    op.drop_column("student_responses", "dataset_import_id")
    op.drop_table("external_identities")
    op.drop_index("ix_dataset_imports_dataset_imported_at", table_name="dataset_imports")
    op.drop_table("dataset_imports")
    op.drop_table("datasets")
