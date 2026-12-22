"""Tests for synthetic, ingestion, and descriptive analysis data tools."""

import csv
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.data.analysis import analyze_interactions
from app.data.ingest import DatasetValidationError, ingest_csv, validate_interaction_csv
from app.data.schemas import DatasetProvenance, InteractionRecord
from app.data.synthetic import generate_interactions, write_synthetic_dataset


def provenance(*, is_synthetic: bool = True) -> DatasetProvenance:
    """Build an explicit test provenance record."""
    return DatasetProvenance(
        dataset_name="test fixture",
        source="generated in test",
        license="CC0-1.0",
        version="1.0",
        retrieved_at=datetime(2025, 1, 1, tzinfo=UTC),
        is_synthetic=is_synthetic,
    )


def test_interaction_schema_rejects_invalid_difficulty_and_time() -> None:
    """Required scientific fields are range-checked at ingestion boundaries."""
    with pytest.raises(ValidationError):
        InteractionRecord(
            student_id="s1",
            session_id="ss1",
            topic_id="t1",
            question_id="q1",
            difficulty=1.1,
            is_correct=True,
            response_time_ms=100,
            responded_at=datetime(2025, 1, 1, tzinfo=UTC),
            is_synthetic=True,
        )
    with pytest.raises(ValidationError):
        InteractionRecord(
            student_id="s1",
            session_id="ss1",
            topic_id="t1",
            question_id="q1",
            difficulty=0.5,
            is_correct=True,
            response_time_ms=-1,
            responded_at=datetime(2025, 1, 1, tzinfo=UTC),
            is_synthetic=True,
        )


def test_generator_is_reproducible_and_marks_each_record_synthetic() -> None:
    """The same seed and configuration produce identical fully labeled events."""
    options = {
        "student_count": 3,
        "topic_count": 2,
        "questions_per_topic": 7,
        "sessions_per_student": 2,
        "interactions_per_session": 4,
        "seed": 19,
    }
    first = generate_interactions(**options)
    second = generate_interactions(**options)

    assert [row.model_dump(mode="json") for row in first] == [
        row.model_dump(mode="json") for row in second
    ]
    assert len(first) == 24
    assert {row.student_id for row in first} == {f"student-{index:05d}" for index in range(1, 4)}
    assert {row.topic_id for row in first} == {"topic-001", "topic-002"}
    observed_question_ids = {row.question_id for row in first}
    assert 1 < len(observed_question_ids) <= 14
    assert len({row.difficulty for row in first}) > 1
    assert all(row.is_synthetic for row in first)


def test_generator_rejects_nonpositive_dimensions() -> None:
    """Empty dimensions are rejected instead of producing misleading fixtures."""
    with pytest.raises(ValueError, match="at least 1"):
        generate_interactions(student_count=0)


def test_ingestion_archives_raw_and_writes_deterministic_processed_file(tmp_path: Path) -> None:
    """Ingestion validates, preserves source bytes, and records a content digest."""
    source = write_synthetic_dataset(
        tmp_path / "source.csv",
        student_count=2,
        topic_count=2,
        questions_per_topic=2,
        sessions_per_student=1,
        interactions_per_session=3,
        seed=11,
    )
    raw_dir = tmp_path / "raw"
    processed_dir = tmp_path / "processed"

    raw_path, processed_path = ingest_csv(
        source, provenance(), raw_dir=raw_dir, processed_dir=processed_dir
    )
    first_content = processed_path.read_bytes()
    raw_path_again, processed_path_again = ingest_csv(
        source, provenance(), raw_dir=raw_dir, processed_dir=processed_dir
    )

    assert raw_path == raw_path_again
    assert raw_path.read_bytes() == source.read_bytes()
    assert processed_path == processed_path_again
    assert processed_path.read_bytes() == first_content
    sidecar = json.loads(processed_path.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    assert sidecar["is_synthetic"] is True
    assert len(sidecar["sha256"]) == 64
    assert sidecar["processing_version"] == "1.0.0"
    assert len(validate_interaction_csv(processed_path)) == 6


def test_ingestion_rejects_invalid_rows_and_provenance_mismatch(tmp_path: Path) -> None:
    """Invalid rows and inconsistent synthetic provenance fail before output."""
    source = write_synthetic_dataset(
        tmp_path / "valid.csv",
        student_count=1,
        topic_count=1,
        questions_per_topic=1,
        sessions_per_student=1,
        interactions_per_session=1,
    )
    with source.open("r", encoding="utf-8", newline="") as input_file:
        rows = list(csv.DictReader(input_file))
    rows[0]["response_time_ms"] = "-1"
    invalid = tmp_path / "invalid.csv"
    with invalid.open("w", encoding="utf-8", newline="") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    with pytest.raises(DatasetValidationError, match="Invalid row"):
        validate_interaction_csv(invalid)
    with pytest.raises(DatasetValidationError, match="consistent"):
        ingest_csv(
            source,
            provenance(is_synthetic=False),
            raw_dir=tmp_path / "raw",
            processed_dir=tmp_path / "processed",
        )
    assert not (tmp_path / "raw").exists()


def test_analysis_reports_counts_missingness_and_distributions(tmp_path: Path) -> None:
    """Summary measures describe the supplied records without fitting a model."""
    source = write_synthetic_dataset(
        tmp_path / "analysis.csv",
        student_count=3,
        topic_count=2,
        questions_per_topic=3,
        sessions_per_student=2,
        interactions_per_session=5,
    )

    result = analyze_interactions(source)

    assert result["students"] == 3
    assert result["topics"] == 2
    assert result["responses"] == 30
    assert result["questions"] <= 6
    assert 0 <= result["correct_response_ratio"] <= 1
    assert set(result["missing_values"].values()) == {0}
    assert result["response_time_ms"]["count"] == 30
    assert result["interactions_per_student"]["min"] >= 1
    assert result["is_synthetic"] is True
