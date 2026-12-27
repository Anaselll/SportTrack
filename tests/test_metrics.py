"""Tests for SportTrack metrics and generated dataset integrity."""

import csv
from pathlib import Path

import pytest

from src.metrics import cumulative_duration, progress_per_activity, speed_kmh
from src.models import Session
from src.validation import validate_session


def test_speed_kmh_zero_duration_returns_none() -> None:
    """Zero duration must make speed_kmh return None without crashing."""
    session = Session(
        athlete="Ali",
        date="2026-10-10",
        activity="course",
        duration_min=0.0,
        distance_km=5.0,
    )
    assert speed_kmh(session) is None


def test_speed_kmh_calculates_expected_value() -> None:
    """10 km in 30 minutes should equal 20.0 km/h."""
    session = Session(
        athlete="Sara",
        date="2026-10-12",
        activity="vélo",
        duration_min=30.0,
        distance_km=10.0,
    )
    assert speed_kmh(session) == pytest.approx(20.0)


def test_cumulative_duration_changes_when_session_edited() -> None:
    """Editing a session's duration must change cumulative_duration."""
    sessions = [
        Session("Ali", "2026-10-01", "course", 30.0, 5.0),
        Session("Ali", "2026-10-03", "vélo", 60.0, 25.0),
    ]
    initial_total = cumulative_duration(sessions)
    assert initial_total == pytest.approx(90.0)

    sessions[0].duration_min = 45.0
    updated_total = cumulative_duration(sessions)
    assert updated_total != initial_total
    assert updated_total == pytest.approx(105.0)


def test_cumulative_duration_empty() -> None:
    """Empty session list should return 0.0."""
    assert cumulative_duration([]) == 0.0


def test_progress_per_activity_only_compares_same_activity() -> None:
    """Progress for an activity must ignore sessions from other activities."""
    sessions = [
        # Unrelated fast vélo session should not affect course progress
        Session("Ali", "2026-10-01", "vélo", 60.0, 30.0),
        Session("Ali", "2026-10-10", "course", 60.0, 12.0),
        Session("Ali", "2026-10-02", "course", 60.0, 10.0),
    ]
    progress = progress_per_activity(sessions, "course")
    assert progress == pytest.approx(20.0)


def test_progress_per_activity_insufficient_sessions_returns_none() -> None:
    """Fewer than 2 valid sessions for an activity should return None."""
    sessions = [Session("Sara", "2026-10-05", "natation", 30.0, 1.2)]
    assert progress_per_activity(sessions, "natation") is None
    assert progress_per_activity(sessions, "course") is None


def test_progress_per_activity_rejects_unknown_activity() -> None:
    """Unknown activity should raise ValueError."""
    with pytest.raises(ValueError, match="activity"):
        progress_per_activity([], "tennis")


def test_generated_csv_has_60_valid_sessions() -> None:
    """data/sessions.csv must contain 60 valid sessions for Ali, Sara, Youssef."""
    csv_path = Path(__file__).resolve().parent.parent / "data" / "sessions.csv"
    assert csv_path.exists()

    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    assert len(rows) == 60
    athletes = {row["athlete"] for row in rows}
    assert athletes == {"Ali", "Sara", "Youssef"}

    for row in rows:
        session = Session(
            athlete=row["athlete"],
            date=row["date"],
            activity=row["activity"],
            duration_min=float(row["duration_min"]),
            distance_km=float(row["distance_km"]),
        )
        validate_session(session)
