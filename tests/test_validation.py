"""Tests for session validation."""

import pytest

from src.models import ACTIVITIES, Session
from src.validation import validate_session


@pytest.mark.parametrize("activity", ACTIVITIES)
def test_validate_session_accepts_valid_activities(activity: str) -> None:
    """Valid sessions for every supported activity should pass validation."""
    session = Session(
        athlete="Ali",
        date="2026-10-15",
        activity=activity,
        duration_min=45.0,
        distance_km=10.5,
    )
    validate_session(session)


def test_validate_session_allows_zero_distance() -> None:
    """Zero distance is non-negative and should be accepted."""
    session = Session(
        athlete="Sara",
        date="2026-11-01",
        activity="course",
        duration_min=30.0,
        distance_km=0.0,
    )
    validate_session(session)


@pytest.mark.parametrize("bad_duration", [0, 0.0, -5, -0.1])
def test_validate_session_rejects_non_positive_duration(bad_duration: float) -> None:
    """Duration of zero or less must raise ValueError."""
    session = Session(
        athlete="Ali",
        date="2026-10-15",
        activity="course",
        duration_min=bad_duration,
        distance_km=5.0,
    )
    with pytest.raises(ValueError, match="duration_min"):
        validate_session(session)


@pytest.mark.parametrize("bad_distance", [-0.01, -10])
def test_validate_session_rejects_negative_distance(bad_distance: float) -> None:
    """Negative distance must raise ValueError."""
    session = Session(
        athlete="Sara",
        date="2026-10-15",
        activity="vélo",
        duration_min=40.0,
        distance_km=bad_distance,
    )
    with pytest.raises(ValueError, match="distance_km"):
        validate_session(session)


@pytest.mark.parametrize("bad_activity", ["tennis", "Course", "running", ""])
def test_validate_session_rejects_unknown_activity(bad_activity: str) -> None:
    """Unknown activities must raise ValueError."""
    session = Session(
        athlete="Youssef",
        date="2026-10-15",
        activity=bad_activity,
        duration_min=30.0,
        distance_km=5.0,
    )
    with pytest.raises(ValueError, match="activity"):
        validate_session(session)


@pytest.mark.parametrize("bad_date", ["15/10/2026", "20261015", "2026-13-01", "invalid"])
def test_validate_session_rejects_invalid_date(bad_date: str) -> None:
    """Dates not in valid YYYY-MM-DD format must raise ValueError."""
    session = Session(
        athlete="Youssef",
        date=bad_date,
        activity="natation",
        duration_min=30.0,
        distance_km=1.5,
    )
    with pytest.raises(ValueError, match="date"):
        validate_session(session)


@pytest.mark.parametrize("bad_athlete", ["", "   "])
def test_validate_session_rejects_empty_athlete(bad_athlete: str) -> None:
    """Empty or whitespace-only athlete names must raise ValueError."""
    session = Session(
        athlete=bad_athlete,
        date="2026-10-15",
        activity="course",
        duration_min=30.0,
        distance_km=5.0,
    )
    with pytest.raises(ValueError, match="athlete"):
        validate_session(session)
