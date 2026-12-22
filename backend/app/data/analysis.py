"""Descriptive analysis for validated student interaction CSV data."""

import argparse
import json
from pathlib import Path
from typing import Any

import pandas as pd

from app.data.ingest import validate_interaction_csv


def analyze_interactions(path: Path) -> dict[str, Any]:
    """Report dataset sizes, completeness, response times, and activity counts."""
    records = validate_interaction_csv(path)
    frame = pd.DataFrame([record.model_dump(mode="json") for record in records])
    interactions_per_student = frame.groupby("student_id").size()
    response_times = frame["response_time_ms"]
    return {
        "students": int(frame["student_id"].nunique()),
        "questions": int(frame["question_id"].nunique()),
        "topics": int(frame["topic_id"].nunique()),
        "responses": int(len(frame)),
        "correct_response_ratio": float(frame["is_correct"].mean()),
        "missing_values": {column: int(count) for column, count in frame.isna().sum().items()},
        "response_time_ms": {
            "count": int(response_times.count()),
            "mean": float(response_times.mean()),
            "std": float(response_times.std(ddof=0)),
            "min": int(response_times.min()),
            "median": float(response_times.median()),
            "p90": float(response_times.quantile(0.9)),
            "max": int(response_times.max()),
        },
        "interactions_per_student": {
            "students_with_interactions": int(interactions_per_student.size),
            "min": int(interactions_per_student.min()),
            "median": float(interactions_per_student.median()),
            "mean": float(interactions_per_student.mean()),
            "max": int(interactions_per_student.max()),
        },
        "is_synthetic": bool(frame["is_synthetic"].all()),
    }


def main() -> None:
    """Print descriptive statistics for one input interaction CSV."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Validated interaction CSV")
    args = parser.parse_args()
    print(json.dumps(analyze_interactions(args.input), indent=2))


if __name__ == "__main__":
    main()
