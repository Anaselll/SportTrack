"""Tests for SQLAlchemy-backed MySQL storage and CSV import."""

from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from src.models import Session
from src.storage import (
    add_user,
    export_sessions_csv,
    get_database_url,
    import_csv_to_db,
    init_db,
    load_sessions,
    load_sessions_with_fallback,
    load_users,
    save_csv_sessions,
    save_sessions,
    save_sessions_with_fallback,
)


def _make_memory_engine():
    """Create an in-memory SQLAlchemy engine with no .db file on disk."""
    return create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )


def test_get_database_url_defaults_to_mysql_pymysql(monkeypatch: pytest.MonkeyPatch) -> None:
    """Default database URL should target MySQL via PyMySQL."""
    monkeypatch.delenv("SPORTTRACK_DATABASE_URL", raising=False)
    monkeypatch.delenv("MYSQL_HOST", raising=False)
    monkeypatch.delenv("MYSQL_USER", raising=False)
    monkeypatch.delenv("MYSQL_PASSWORD", raising=False)
    monkeypatch.delenv("MYSQL_DATABASE", raising=False)
    url = get_database_url()
    assert url.startswith("mysql+pymysql://")
    assert "@localhost:3306/sporttrack" in url


def test_save_and_load_sessions_roundtrip() -> None:
    """Sessions saved via SQLAlchemy should round-trip ordered by date and athlete."""
    engine = _make_memory_engine()
    try:
        init_db(engine=engine)
        samples = [
            Session("Sara", "2026-10-12", "vélo", 60.0, 25.5),
            Session("Ali", "2026-10-10", "course", 45.0, 9.0),
        ]
        save_sessions(samples, validate=True, engine=engine)

        loaded = load_sessions(engine=engine)
        assert loaded == [
            Session("Ali", "2026-10-10", "course", 45.0, 9.0),
            Session("Sara", "2026-10-12", "vélo", 60.0, 25.5),
        ]
    finally:
        engine.dispose()


def test_save_sessions_with_validate_rejects_invalid_data() -> None:
    """save_sessions(..., validate=True) must reject invalid sessions."""
    engine = _make_memory_engine()
    try:
        bad = [Session("Ali", "2026-10-10", "course", 0.0, 5.0)]
        with pytest.raises(ValueError, match="duration_min"):
            save_sessions(bad, validate=True, engine=engine)
    finally:
        engine.dispose()


def test_import_csv_to_db_imports_and_validates() -> None:
    """import_csv_to_db should parse CSV bytes, validate, and insert into SQL."""
    engine = _make_memory_engine()
    try:
        csv_bytes = (
            "athlete,date,activity,duration_min,distance_km\n"
            "Ali,2026-10-01,course,30,6.0\n"
            "Sara,2026-10-02,vélo,60,24.0\n"
        ).encode("utf-8")

        count = import_csv_to_db(csv_bytes, replace=True, engine=engine)
        assert count == 2
        loaded = load_sessions(engine=engine)
        assert len(loaded) == 2
        assert loaded[0].athlete == "Ali"
        assert loaded[1].athlete == "Sara"
        assert load_users(engine=engine) == ["Ali", "Sara"]
    finally:
        engine.dispose()


def test_add_and_load_users() -> None:
    """add_user should create users and reject empty or duplicate names."""
    engine = _make_memory_engine()
    try:
        init_db(engine=engine)
        assert add_user("  Nadia  ", engine=engine) == "Nadia"
        assert add_user("Ali", engine=engine) == "Ali"
        assert load_users(engine=engine) == ["Ali", "Nadia"]

        with pytest.raises(ValueError, match="existe déjà"):
            add_user("Nadia", engine=engine)

        with pytest.raises(ValueError, match="vide"):
            add_user("   ", engine=engine)
    finally:
        engine.dispose()


def test_import_csv_to_db_rejects_missing_columns() -> None:
    """import_csv_to_db must reject CSV files missing required columns."""
    engine = _make_memory_engine()
    try:
        bad_csv = b"athlete,date\nAli,2026-10-01\n"
        with pytest.raises(ValueError, match="missing required columns"):
            import_csv_to_db(bad_csv, engine=engine)
    finally:
        engine.dispose()


def test_export_sessions_csv_and_local_fallback(tmp_path: Path) -> None:
    """Fallback should load/save local CSV when MySQL is unavailable, and export CSV bytes."""
    csv_path = tmp_path / "sessions.csv"
    samples = [
        Session("Ali", "2026-10-01", "course", 40.0, 8.0),
        Session("Sara", "2026-10-02", "vélo", 60.0, 24.0),
    ]
    save_csv_sessions(samples, csv_path)

    bad_url = "mysql+pymysql://invalid:invalid@127.0.0.1:1/nonexistent"
    loaded, users, backend = load_sessions_with_fallback(bad_url, csv_path)
    assert backend == "csv"
    assert loaded == samples
    assert users == ["Ali", "Sara"]

    updated = samples + [Session("Youssef", "2026-10-03", "natation", 30.0, 1.5)]
    save_backend = save_sessions_with_fallback(updated, bad_url, csv_path)
    assert save_backend == "csv"

    csv_bytes = export_sessions_csv(updated)
    text = csv_bytes.decode("utf-8")
    assert text.startswith("athlete,date,activity,duration_min,distance_km")
    assert "Youssef,2026-10-03,natation,30.0,1.5" in text
