"""Read-only integration checks for a migrated disposable PostgreSQL database."""

import os

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.dialects.postgresql import JSONB

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="Set TEST_DATABASE_URL to a disposable database migrated to Alembic head.",
)


def test_postgres_manifest_type_and_response_lineage_constraints() -> None:
    """The live PostgreSQL schema has JSONB and nullable legacy lineage."""
    assert TEST_DATABASE_URL is not None
    engine = create_engine(TEST_DATABASE_URL)
    try:
        inspector = inspect(engine)
        manifest_column = next(
            column
            for column in inspector.get_columns("dataset_imports")
            if column["name"] == "manifest_snapshot"
        )
        response_columns = {
            column["name"]: column for column in inspector.get_columns("student_responses")
        }
        check_names = {
            check["name"] for check in inspector.get_check_constraints("student_responses")
        }
        unique_names = {
            constraint["name"]
            for constraint in inspector.get_unique_constraints("student_responses")
        }

        assert isinstance(manifest_column["type"], JSONB)
        assert response_columns["dataset_import_id"]["nullable"] is True
        assert response_columns["source_row_number"]["nullable"] is True
        assert "ck_student_responses_source_row_positive" in check_names
        assert "ck_student_responses_import_lineage_pair" in check_names
        assert "uq_student_responses_import_row" in unique_names
    finally:
        engine.dispose()
