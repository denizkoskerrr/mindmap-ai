"""Dataset provenance, successful import records, and external identity mappings."""

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.learning import StudentResponse


class Dataset(Base):
    """A version-scoped dataset identity and its source-level provenance."""

    __tablename__ = "datasets"
    __table_args__ = (UniqueConstraint("dataset_key", name="uq_datasets_dataset_key"),)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    dataset_key: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    source: Mapped[str] = mapped_column(String(500), nullable=False)
    license: Mapped[str] = mapped_column(String(200), nullable=False)
    source_version: Mapped[str] = mapped_column(String(80), nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    imports: Mapped[list["DatasetImport"]] = relationship(back_populates="dataset")
    external_identities: Mapped[list["ExternalIdentity"]] = relationship(back_populates="dataset")


class DatasetImport(Base):
    """A committed dataset import and a snapshot of the manifest used for it."""

    __tablename__ = "dataset_imports"
    __table_args__ = (
        CheckConstraint(
            "length(source_sha256) = 64", name="ck_dataset_import_source_sha256_length"
        ),
        CheckConstraint(
            "length(processed_sha256) = 64", name="ck_dataset_import_processed_sha256_length"
        ),
        CheckConstraint("source_row_count >= 0", name="ck_dataset_import_source_rows_nonnegative"),
        CheckConstraint(
            "response_row_count >= 0", name="ck_dataset_import_response_rows_nonnegative"
        ),
        UniqueConstraint(
            "dataset_id",
            "processed_sha256",
            "processing_version",
            name="uq_dataset_import_processed_content",
        ),
        Index("ix_dataset_imports_dataset_imported_at", "dataset_id", "imported_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    dataset_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("datasets.id", ondelete="RESTRICT"), nullable=False
    )
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    processed_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    processing_version: Mapped[str] = mapped_column(String(80), nullable=False)
    manifest_snapshot: Mapped[dict[str, object]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False
    )
    source_row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    response_row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    dataset: Mapped[Dataset] = relationship(back_populates="imports")
    responses: Mapped[list["StudentResponse"]] = relationship(back_populates="dataset_import")


class ExternalIdentity(Base):
    """Maps one dataset-scoped external identifier to a stable internal UUID.

    ``internal_id`` is polymorphic and intentionally has no SQL foreign key.
    The identity service must check that it exists in the table selected by
    ``entity_type``.
    """

    __tablename__ = "external_identities"
    __table_args__ = (
        CheckConstraint(
            "entity_type IN ('subject', 'topic', 'question', 'student', 'session')",
            name="ck_external_identities_entity_type",
        ),
        CheckConstraint(
            "length(external_id) > 0", name="ck_external_identities_external_id_nonempty"
        ),
        UniqueConstraint(
            "dataset_id",
            "entity_type",
            "external_id",
            name="uq_external_identity_dataset_external",
        ),
        UniqueConstraint(
            "dataset_id",
            "entity_type",
            "internal_id",
            name="uq_external_identity_dataset_internal",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    dataset_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("datasets.id", ondelete="RESTRICT"), nullable=False
    )
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    external_id: Mapped[str] = mapped_column(String(1536), nullable=False)
    internal_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    dataset: Mapped[Dataset] = relationship(back_populates="external_identities")
