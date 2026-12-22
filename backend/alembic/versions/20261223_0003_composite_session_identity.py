"""Allow reversible composite student/session external identity keys."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261223_0003"
down_revision: str | None = "20261222_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Widen external IDs for versioned composite session encodings."""
    op.alter_column(
        "external_identities",
        "external_id",
        existing_type=sa.String(length=120),
        type_=sa.String(length=1536),
        existing_nullable=False,
    )


def downgrade() -> None:
    """Restore the former limit when all composite mappings fit within it."""
    op.alter_column(
        "external_identities",
        "external_id",
        existing_type=sa.String(length=1536),
        type_=sa.String(length=120),
        existing_nullable=False,
    )
