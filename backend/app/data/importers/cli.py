"""Import an already processed interaction CSV into the configured PostgreSQL database."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from sqlalchemy.orm import Session

from app.data.importers.persistence import PersistenceResult, persist_processed_csv
from app.db.session import get_session_factory


def main(argv: Sequence[str] | None = None) -> int:
    """Import a processed CSV and commit or roll back its caller-owned transaction."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("processed_csv", type=Path, help="validated processed interaction CSV")
    parser.add_argument("manifest", type=Path, help="provenance manifest for the processed CSV")
    args = parser.parse_args(argv)

    session: Session | None = None
    try:
        session = get_session_factory()()
        result = persist_processed_csv(session, args.processed_csv, args.manifest)
        if result.status == "prepared":
            session.commit()
            _print_imported(result)
        elif result.status == "already_imported":
            # End the read transaction and release the dataset advisory lock without writing.
            session.rollback()
            _print_already_imported(result)
        else:
            raise RuntimeError(f"Unexpected persistence result status: {result.status!r}")
        return 0
    except Exception as error:
        rollback_error = _rollback_after_failure(session)
        if rollback_error is None:
            print(f"Import failed: {error}", file=sys.stderr)
        else:
            print(
                f"Import failed: {error}; transaction rollback also failed: {rollback_error}",
                file=sys.stderr,
            )
        return 1
    finally:
        if session is not None:
            session.close()


def _rollback_after_failure(session: Session | None) -> Exception | None:
    """Roll back any active caller transaction and return rollback failure details."""
    if session is None:
        return None
    try:
        session.rollback()
    except Exception as error:  # The original failure remains the primary CLI error.
        return error
    return None


def _print_imported(result: PersistenceResult) -> None:
    """Print the durable outcome after the caller transaction committed."""
    print(
        f"Import committed: dataset_import_id={result.dataset_import_id}; "
        f"responses={result.responses_staged}"
    )


def _print_already_imported(result: PersistenceResult) -> None:
    """Print the no-op outcome for an import that was already committed."""
    print(f"Already imported: dataset_import_id={result.dataset_import_id}; no new rows written")


if __name__ == "__main__":
    raise SystemExit(main())
