"""Validate CSV data, preserve its raw copy, and write processed artifacts."""

import argparse
import csv
import hashlib
import io
import json
import re
from pathlib import Path
from typing import TextIO

from pydantic import ValidationError

from app.data.schemas import DatasetProvenance, InteractionRecord
from app.data.synthetic import CSV_FIELDS

PROCESSING_VERSION = "1.0.0"


class DatasetValidationError(ValueError):
    """Raised when an input CSV violates the interaction record schema."""


def sha256_file(path: Path) -> str:
    """Calculate a file digest using bounded memory."""
    digest = hashlib.sha256()
    with path.open("rb") as input_file:
        for chunk in iter(lambda: input_file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_interaction_csv(path: Path) -> list[InteractionRecord]:
    """Read and validate every CSV row before any output files are written."""
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as input_file:
            return _validate_interaction_csv_stream(input_file)
    except UnicodeDecodeError as error:
        raise DatasetValidationError("CSV must be UTF-8 encoded") from error


def validate_interaction_csv_bytes(content: bytes) -> list[InteractionRecord]:
    """Validate a byte snapshot without reopening the source path.

    Persistence uses this entry point so the digest and parsed rows come from
    the same immutable bytes. Path-based ingestion remains streaming.
    """
    try:
        text_content = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise DatasetValidationError("CSV must be UTF-8 encoded") from error
    return _validate_interaction_csv_stream(io.StringIO(text_content, newline=""))


def _validate_interaction_csv_stream(input_file: TextIO) -> list[InteractionRecord]:
    """Validate all data rows from an already-open text stream."""
    records: list[InteractionRecord] = []
    reader = csv.DictReader(input_file)
    if reader.fieldnames is None:
        raise DatasetValidationError("CSV file has no header")
    if set(reader.fieldnames) != set(CSV_FIELDS):
        missing = sorted(set(CSV_FIELDS) - set(reader.fieldnames))
        extra = sorted(set(reader.fieldnames) - set(CSV_FIELDS))
        raise DatasetValidationError(
            f"CSV columns do not match schema; missing={missing}, extra={extra}"
        )
    for row_number, row in enumerate(reader, start=2):
        try:
            records.append(InteractionRecord.model_validate(row))
        except ValidationError as error:
            raise DatasetValidationError(f"Invalid row {row_number}: {error}") from error
    if not records:
        raise DatasetValidationError("CSV contains no interaction records")
    return records


def ingest_csv(
    source_path: Path,
    provenance: DatasetProvenance,
    *,
    raw_dir: Path,
    processed_dir: Path,
) -> tuple[Path, Path]:
    """Validate, archive, and normalize one CSV dataset with a provenance sidecar."""
    if not source_path.is_file():
        raise FileNotFoundError(source_path)
    records = validate_interaction_csv(source_path)
    row_types = {record.is_synthetic for record in records}
    if len(row_types) != 1 or provenance.is_synthetic != next(iter(row_types)):
        raise DatasetValidationError(
            "Record synthetic labels must be consistent with dataset provenance"
        )

    digest = sha256_file(source_path)
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", provenance.dataset_name).strip("-").lower()
    if not slug:
        raise DatasetValidationError("Dataset name must contain an alphanumeric character")
    raw_dir.mkdir(parents=True, exist_ok=True)
    processed_dir.mkdir(parents=True, exist_ok=True)
    raw_path = raw_dir / f"{slug}-{digest[:12]}.csv"
    processed_path = processed_dir / f"{slug}-{digest[:12]}.csv"
    raw_path.write_bytes(source_path.read_bytes())

    with processed_path.open("w", encoding="utf-8", newline="") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=CSV_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(record.model_dump(mode="json") for record in records)

    processed_provenance = provenance.model_copy(
        update={"sha256": digest, "processing_version": PROCESSING_VERSION}
    )
    manifest_path = processed_path.with_suffix(".manifest.json")
    manifest_path.write_text(
        json.dumps(processed_provenance.model_dump(mode="json"), indent=2) + "\n", encoding="utf-8"
    )
    return raw_path, processed_path


def main() -> None:
    """Validate and ingest a CSV using a JSON provenance manifest."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--raw-dir", type=Path, default=Path("datasets/raw"))
    parser.add_argument("--processed-dir", type=Path, default=Path("datasets/processed"))
    args = parser.parse_args()
    provenance = DatasetProvenance.model_validate_json(args.manifest.read_text(encoding="utf-8"))
    raw_path, processed_path = ingest_csv(
        args.source, provenance, raw_dir=args.raw_dir, processed_dir=args.processed_dir
    )
    print(f"Archived raw data at {raw_path}; validated processed data at {processed_path}")


if __name__ == "__main__":
    main()
