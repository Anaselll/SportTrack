"""Tests for SQLAlchemy-backed session persistence."""

from pathlib import Path

import pytest

from src.models import Session
from src.storage import DEFAULT_DB_PATH, init_db, load_sessions, save_sessions


def test_load_sessions_missing_db_raises_file_not_found(tmp_path: Path) -> None:
    """Loading from a non-existent SQLite file should raise FileNotFoundError."""
    missing = tmp_path / "missing.db"
    with pytest.raises(FileNotFoundError):
        load_sessions(missing)


def test_save_and_load_sessions_roundtrip(tmp_path: Path) -> None:
    """Sessions saved via SQLAlchemy should round-trip cleanly."""
    db_path = tmp_path / "test_sporttrack.db"
    init_db(db_path)

    samples = [
        Session("Sara", "2026-10-12", "vélo", 60.0, 25.5),
        Session("Ali", "2026-10-10", "course", 45.0, 9.0),
    ]
    save_sessions(samples, db_path, validate=True)

    loaded = load_sessions(db_path)
    assert loaded == [
        Session("Ali", "2026-10-10", "course", 45.0, 9.0),
        Session("Sara", "2026-10-12", "vélo", 60.0, 25.5),
    ]


def test_save_sessions_with_validate_rejects_invalid_data(tmp_path: Path) -> None:
    """save_sessions(..., validate=True) must reject invalid sessions."""
    db_path = tmp_path / "invalid.db"
    bad = [Session("Ali", "2026-10-10", "course", 0.0, 5.0)]
    with pytest.raises(ValueError, match="duration_min"):
        save_sessions(bad, db_path, validate=True)


def test_default_sqlite_db_contains_60_sessions() -> None:
    """The seeded SQLite database must contain 60 valid sessions."""
    db_path = Path(__file__).resolve().parent.parent / DEFAULT_DB_PATH
    assert db_path.exists()
    sessions = load_sessions(db_path)
    assert len(sessions) == 60
    assert {s.athlete for s in sessions} == {"Ali", "Sara", "Youssef"}
