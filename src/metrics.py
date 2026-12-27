"""Performance metric calculations for SportTrack."""

from collections.abc import Iterable

from src.models import ACTIVITIES, Session


def speed_kmh(session: Session) -> float | None:
    """Calculate average speed in km/h for a session.

    Args:
        session: The training session.

    Returns:
        Speed in km/h, or None if duration_min is zero or negative.
    """
    if session.duration_min <= 0:
        return None
    return session.distance_km / (session.duration_min / 60.0)


def cumulative_duration(sessions: Iterable[Session]) -> float:
    """Calculate the total duration in minutes across all given sessions.

    Args:
        sessions: An iterable of Session objects.

    Returns:
        Total duration in minutes as a float.
    """
    return float(sum(session.duration_min for session in sessions))


def progress_per_activity(sessions: Iterable[Session], activity: str) -> float | None:
    """Calculate percentage speed progress for a single activity over time.

    Compares the earliest and latest sessions (by ISO date) within the same
    activity only, never across different activities.

    Args:
        sessions: An iterable of Session objects.
        activity: Activity name to filter by (must be in ACTIVITIES).

    Returns:
        Percentage change in speed from the first to the last session
        (e.g. 20.0 for +20%), or None if fewer than 2 valid sessions exist
        or the initial speed is zero.

    Raises:
        ValueError: If activity is not in ACTIVITIES.
    """
    if activity not in ACTIVITIES:
        raise ValueError(
            f"Unknown activity {activity!r}. Must be one of {ACTIVITIES}."
        )

    matching = sorted(
        (s for s in sessions if s.activity == activity),
        key=lambda s: s.date,
    )
    speeds = [spd for s in matching if (spd := speed_kmh(s)) is not None]

    if len(speeds) < 2 or speeds[0] == 0:
        return None

    return ((speeds[-1] - speeds[0]) / speeds[0]) * 100.0
