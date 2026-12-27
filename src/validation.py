"""Validation rules for SportTrack sessions."""

from datetime import date
import math
import re

from src.models import ACTIVITIES, Session

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _is_valid_number(value: object) -> bool:
    """Return True if value is a finite int or float (excluding bool)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate_session(session: Session) -> None:
    """Validate a Session instance and raise ValueError if any field is invalid.

    Args:
        session: The Session object to validate.

    Raises:
        ValueError: If athlete is empty, date is not YYYY-MM-DD, activity is
            unknown, duration_min is <= 0, or distance_km is < 0.
    """
    if not isinstance(session.athlete, str) or not session.athlete.strip():
        raise ValueError("athlete must be a non-empty string.")

    if not isinstance(session.date, str) or not _ISO_DATE_RE.match(session.date):
        raise ValueError(f"date must be an ISO string (YYYY-MM-DD), got {session.date!r}.")
    try:
        date.fromisoformat(session.date)
    except ValueError as exc:
        raise ValueError(f"date is not a valid calendar date: {session.date!r}.") from exc

    if session.activity not in ACTIVITIES:
        raise ValueError(
            f"Unknown activity {session.activity!r}. Must be one of {ACTIVITIES}."
        )

    if not _is_valid_number(session.duration_min) or session.duration_min <= 0:
        raise ValueError(
            f"duration_min must be greater than 0, got {session.duration_min!r}."
        )

    if not _is_valid_number(session.distance_km) or session.distance_km < 0:
        raise ValueError(
            f"distance_km must be non-negative, got {session.distance_km!r}."
        )
