"""Weekly comparison and goal tracking for SportTrack.

Computes ISO-week totals, compares the last 2 ISO weeks (always keeping empty
weeks with total 0.0), and tracks progress against a weekly goal in minutes.
Dates stay ISO strings (YYYY-MM-DD) and durations stay in minutes.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from src.metrics import cumulative_duration
from src.models import Session


@dataclass(frozen=True)
class WeeklyComparison:
    """Comparison between the previous and current ISO weeks."""

    previous_week: str
    current_week: str
    previous_total_min: float
    current_total_min: float
    delta_min: float
    delta_pct: float | None
    previous_sessions: int
    current_sessions: int
    previous_start: str
    previous_end: str
    current_start: str
    current_end: str


@dataclass(frozen=True)
class GoalProgress:
    """Weekly training goal progress in minutes."""

    week: str
    goal_min: float
    done_min: float
    remaining_min: float
    progress_pct: float
    achieved: bool


def _format_iso_week(day: date) -> str:
    """Format a date as ``YYYY-Www`` using its ISO calendar year and week."""
    iso_year, iso_week, _ = day.isocalendar()
    return f"{iso_year}-W{iso_week:02d}"


def iso_week_key(date_str: str) -> str:
    """Return the ISO week key (``YYYY-Www``) for an ISO date string."""
    return _format_iso_week(date.fromisoformat(date_str))


def parse_iso_week(week_key: str) -> tuple[int, int]:
    """Parse an ISO week key like ``2026-W52`` into ``(iso_year, iso_week)``."""
    year_part, week_part = week_key.split("-W")
    return int(year_part), int(week_part)


def week_bounds(week_key: str) -> tuple[str, str]:
    """Return ``(monday_iso, sunday_iso)`` for the given ISO week key."""
    iso_year, iso_week = parse_iso_week(week_key)
    monday = date.fromisocalendar(iso_year, iso_week, 1)
    sunday = monday + timedelta(days=6)
    return monday.isoformat(), sunday.isoformat()


def _resolve_reference_date(
    sessions: Sequence[Session],
    reference_date: str | None,
) -> date:
    """Determine the reference date for ISO week calculations."""
    if reference_date is not None:
        return date.fromisoformat(reference_date)
    if sessions:
        return date.fromisoformat(max(s.date for s in sessions))
    return date.today()


def last_two_iso_weeks(reference_date: str | None = None) -> list[str]:
    """Return ``[previous_week, current_week]`` ISO week keys in order.

    Args:
        reference_date: ISO date string (``YYYY-MM-DD``). Defaults to today.

    Returns:
        Two-element list ``[previous_week, current_week]``.
    """
    ref = date.fromisoformat(reference_date) if reference_date is not None else date.today()
    current_monday = ref - timedelta(days=ref.isoweekday() - 1)
    previous_monday = current_monday - timedelta(days=7)
    return [_format_iso_week(previous_monday), _format_iso_week(current_monday)]


def weekly_totals(
    sessions: Iterable[Session],
    weeks: Sequence[str] | None = None,
) -> dict[str, float]:
    """Aggregate total duration in minutes per ISO week.

    If ``weeks`` is provided, every requested week is included in the returned
    dictionary with ``0.0`` when no sessions fall in that week.

    Args:
        sessions: Iterable of Session objects.
        weeks: Optional ordered sequence of ISO week keys to guarantee presence.

    Returns:
        Dictionary mapping ISO week key (``YYYY-Www``) to total minutes.
    """
    grouped: dict[str, list[Session]] = {}
    for session in sessions:
        key = iso_week_key(session.date)
        grouped.setdefault(key, []).append(session)

    if weeks is not None:
        return {week: cumulative_duration(grouped.get(week, ())) for week in weeks}

    return {week: cumulative_duration(grouped[week]) for week in sorted(grouped)}


def weekly_series_with_gaps(
    sessions: Iterable[Session],
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, float]:
    """Return weekly totals for every consecutive ISO week, filling empty weeks with 0.0."""
    session_list = list(sessions)
    if not session_list and (start_date is None or end_date is None):
        return {}

    start = (
        date.fromisoformat(start_date)
        if start_date is not None
        else date.fromisoformat(min(s.date for s in session_list))
    )
    end = (
        date.fromisoformat(end_date)
        if end_date is not None
        else date.fromisoformat(max(s.date for s in session_list))
    )

    monday = start - timedelta(days=start.isoweekday() - 1)
    end_monday = end - timedelta(days=end.isoweekday() - 1)

    weeks: list[str] = []
    cursor = monday
    while cursor <= end_monday:
        weeks.append(_format_iso_week(cursor))
        cursor += timedelta(days=7)

    return weekly_totals(session_list, weeks=weeks)


def compare_last_two_weeks(
    sessions: Iterable[Session],
    reference_date: str | None = None,
) -> WeeklyComparison:
    """Compare total duration between the last 2 ISO weeks.

    Empty weeks always appear with total ``0.0``. When ``reference_date`` is
    omitted, the latest session date is used (or today when there are no
    sessions).

    Args:
        sessions: Iterable of Session objects.
        reference_date: Optional ISO date string (``YYYY-MM-DD``).

    Returns:
        WeeklyComparison summary for the previous and current ISO weeks.
    """
    session_list = list(sessions)
    ref = _resolve_reference_date(session_list, reference_date)
    prev_week, curr_week = last_two_iso_weeks(ref.isoformat())
    totals = weekly_totals(session_list, weeks=[prev_week, curr_week])

    prev_total = totals[prev_week]
    curr_total = totals[curr_week]
    delta_min = curr_total - prev_total
    delta_pct = None if prev_total == 0 else (delta_min / prev_total) * 100.0

    prev_count = sum(1 for s in session_list if iso_week_key(s.date) == prev_week)
    curr_count = sum(1 for s in session_list if iso_week_key(s.date) == curr_week)

    prev_start, prev_end = week_bounds(prev_week)
    curr_start, curr_end = week_bounds(curr_week)

    return WeeklyComparison(
        previous_week=prev_week,
        current_week=curr_week,
        previous_total_min=prev_total,
        current_total_min=curr_total,
        delta_min=delta_min,
        delta_pct=delta_pct,
        previous_sessions=prev_count,
        current_sessions=curr_count,
        previous_start=prev_start,
        previous_end=prev_end,
        current_start=curr_start,
        current_end=curr_end,
    )


def weekly_goal_status(
    sessions: Iterable[Session],
    goal_min: float,
    reference_date: str | None = None,
) -> GoalProgress:
    """Evaluate weekly training progress against a goal in minutes.

    Args:
        sessions: Iterable of Session objects.
        goal_min: Target weekly duration in minutes (must be > 0).
        reference_date: Optional ISO date string selecting the target ISO week.

    Returns:
        GoalProgress describing done vs goal minutes.

    Raises:
        ValueError: If ``goal_min`` is not positive.
    """
    if goal_min <= 0:
        raise ValueError(f"goal_min must be greater than 0, got {goal_min!r}.")

    session_list = list(sessions)
    ref = _resolve_reference_date(session_list, reference_date)
    week = _format_iso_week(ref)
    done_min = weekly_totals(session_list, weeks=[week])[week]
    remaining_min = max(0.0, goal_min - done_min)
    progress_pct = (done_min / goal_min) * 100.0

    return GoalProgress(
        week=week,
        goal_min=float(goal_min),
        done_min=done_min,
        remaining_min=remaining_min,
        progress_pct=progress_pct,
        achieved=done_min >= goal_min,
    )
