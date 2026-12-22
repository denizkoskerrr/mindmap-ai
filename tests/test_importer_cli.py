"""Tests for CLI argument handling and transaction ownership."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.data.importers import cli
from app.data.importers.persistence import PersistenceResult
from app.db.base import Base
from app.models import User


class _RecordingSession(Session):
    """Track explicit CLI transaction and close calls while using a real database session."""

    def __init__(self, *args, calls: list[str], **kwargs) -> None:
        self.calls = calls
        super().__init__(*args, **kwargs)

    def commit(self) -> None:
        self.calls.append("commit")
        super().commit()

    def rollback(self) -> None:
        self.calls.append("rollback")
        super().rollback()

    def close(self) -> None:
        self.calls.append("close")
        super().close()


@pytest.fixture
def cli_database(tmp_path: Path):
    """Create an isolated SQLite schema and a call-recording session factory."""
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'cli-test.sqlite3'}")
    Base.metadata.create_all(engine)
    calls: list[str] = []
    factory = sessionmaker(bind=engine, class_=_RecordingSession, calls=calls)
    yield engine, factory, calls
    engine.dispose()


def _result(status: str) -> PersistenceResult:
    return PersistenceResult(
        status=status,  # type: ignore[arg-type]
        dataset_id=uuid4(),
        dataset_import_id=uuid4(),
        source_sha256="a" * 64,
        processed_sha256="b" * 64,
        processing_version="1.0.0",
        source_row_count=2,
        responses_staged=2 if status == "prepared" else 0,
        sessions_created=1 if status == "prepared" else 0,
        catalog_entities_resolved=49 if status == "prepared" else 0,
    )


def test_cli_requires_processed_csv_and_manifest(monkeypatch: pytest.MonkeyPatch) -> None:
    """Argument parsing fails before database sessions are constructed."""
    monkeypatch.setattr(cli, "get_session_factory", lambda: pytest.fail("unexpected session"))

    with pytest.raises(SystemExit) as error:
        cli.main(["only-one-path.csv"])

    assert error.value.code == 2


def test_cli_commits_a_new_import_and_closes_session(
    cli_database, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    engine, factory, calls = cli_database
    csv_path = Path("processed.csv")
    manifest_path = Path("processed.manifest.json")
    result = _result("prepared")
    observed_paths: list[Path] = []

    def persist(session: Session, processed_csv_path: Path, manifest: Path) -> PersistenceResult:
        observed_paths.extend((processed_csv_path, manifest))
        session.add(User(display_name="CLI fixture", is_synthetic=True))
        return result

    monkeypatch.setattr(cli, "get_session_factory", lambda: factory)
    monkeypatch.setattr(cli, "persist_processed_csv", persist)

    exit_code = cli.main([str(csv_path), str(manifest_path)])

    assert exit_code == 0
    assert observed_paths == [csv_path, manifest_path]
    assert calls == ["commit", "close"]
    assert "Import committed" in capsys.readouterr().out
    with Session(engine) as observer:
        assert observer.scalar(select(func.count()).select_from(User)) == 1


def test_cli_does_not_commit_an_already_imported_result(
    cli_database, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _, factory, calls = cli_database
    result = _result("already_imported")
    monkeypatch.setattr(cli, "get_session_factory", lambda: factory)
    monkeypatch.setattr(cli, "persist_processed_csv", lambda *_args: result)

    exit_code = cli.main(["processed.csv", "processed.manifest.json"])

    assert exit_code == 0
    assert calls == ["rollback", "close"]
    assert "Already imported" in capsys.readouterr().out


def test_cli_rolls_back_on_failure_and_closes_session(
    cli_database, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    engine, factory, calls = cli_database

    def fail_after_staging(session: Session, *_args) -> PersistenceResult:
        session.add(User(display_name="rolled back CLI fixture", is_synthetic=True))
        raise ValueError("invalid source data")

    monkeypatch.setattr(cli, "get_session_factory", lambda: factory)
    monkeypatch.setattr(cli, "persist_processed_csv", fail_after_staging)

    exit_code = cli.main(["processed.csv", "processed.manifest.json"])

    assert exit_code == 1
    assert calls == ["rollback", "close"]
    assert "Import failed: invalid source data" in capsys.readouterr().err
    with Session(engine) as observer:
        assert observer.scalar(select(func.count()).select_from(User)) == 0


def test_cli_rolls_back_when_commit_fails(
    cli_database, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A failed caller commit is rolled back and reported as a failed import."""
    engine, _, calls = cli_database

    class _CommitFailureSession(_RecordingSession):
        def commit(self) -> None:
            self.calls.append("commit")
            raise RuntimeError("database commit failed")

    factory = sessionmaker(bind=engine, class_=_CommitFailureSession, calls=calls)

    def persist(session: Session, *_args) -> PersistenceResult:
        session.add(User(display_name="failed commit fixture", is_synthetic=True))
        return _result("prepared")

    monkeypatch.setattr(cli, "get_session_factory", lambda: factory)
    monkeypatch.setattr(cli, "persist_processed_csv", persist)

    exit_code = cli.main(["processed.csv", "processed.manifest.json"])

    assert exit_code == 1
    assert calls == ["commit", "rollback", "close"]
    assert "Import failed: database commit failed" in capsys.readouterr().err
    with Session(engine) as observer:
        assert observer.scalar(select(func.count()).select_from(User)) == 0
