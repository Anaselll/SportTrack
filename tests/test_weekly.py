"""Tests for weekly comparison, goal tracking, and consistency rules."""

import csv
from pathlib import Path

import pytest

from src.consistency import check_session, find_suspicious_sessions, summarize_flags_by_rule
from src.metrics import cumulative_duration
from src.models import Session
from src.weekly import (
    compare_last_two_weeks,
    iso_week_key,
    last_two_iso_weeks,
    weekly_goal_status,
    weekly_series_with_gaps,
    weekly_totals,
)


def test_empty_week_still_appears_with_zero() -> None:
    """A week with no sessions must still appear with total 0.0."""
    # Only a session in 2026-W52; 2026-W51 has no sessions.
    sessions = [Session("Ali", "2026-12-23", "course", 60.0, 11.0)]

    comparison = compare_last_two_weeks(sessions, reference_date="2026-12-23")
    assert comparison.previous_week == "2026-W51"
    assert comparison.current_week == "2026-W52"
    assert comparison.previous_total_min == 0.0
    assert comparison.current_total_min == pytest.approx(60.0)
    assert comparison.previous_sessions == 0
    assert comparison.current_sessions == 1
    assert comparison.delta_pct is None


def test_both_weeks_empty_appear_with_zero() -> None:
    """When there are no sessions at all, both ISO weeks appear with 0.0."""
    comparison = compare_last_two_weeks([], reference_date="2026-12-29")
    assert comparison.previous_week == "2026-W52"
    assert comparison.current_week == "2026-W53"
    assert comparison.previous_total_min == 0.0
    assert comparison.current_total_min == 0.0
    assert comparison.delta_min == 0.0


def test_weekly_series_fills_empty_gap_weeks_with_zero() -> None:
    """Intermediate weeks without sessions must appear with total 0.0."""
    sessions = [
        Session("Sara", "2026-10-05", "course", 40.0, 7.0),   # W41
        Session("Sara", "2026-10-26", "vélo", 90.0, 35.0),    # W44
    ]
    series = weekly_series_with_gaps(sessions)
    assert list(series.keys()) == ["2026-W41", "2026-W42", "2026-W43", "2026-W44"]
    assert series["2026-W41"] == pytest.approx(40.0)
    assert series["2026-W42"] == 0.0
    assert series["2026-W43"] == 0.0
    assert series["2026-W44"] == pytest.approx(90.0)


def test_editing_session_updates_cumulative_and_weekly_totals() -> None:
    """Editing a session must update both cumulative_duration and weekly totals."""
    sessions = [
        Session("Ali", "2026-12-16", "course", 45.0, 8.0),   # W51
        Session("Ali", "2026-12-23", "vélo", 60.0, 26.0),    # W52
    ]

    before_total = cumulative_duration(sessions)
    before_cmp = compare_last_two_weeks(sessions, reference_date="2026-12-23")
    assert before_total == pytest.approx(105.0)
    assert before_cmp.previous_total_min == pytest.approx(45.0)
    assert before_cmp.current_total_min == pytest.approx(60.0)

    # Edit session duration and move it to the current week
    sessions[0].duration_min = 75.0
    after_total = cumulative_duration(sessions)
    after_cmp = compare_last_two_weeks(sessions, reference_date="2026-12-23")

    assert after_total == pytest.approx(135.0)
    assert after_cmp.previous_total_min == pytest.approx(75.0)
    assert after_cmp.delta_min == pytest.approx(-15.0)

    sessions[0].date = "2026-12-24"
    moved_cmp = compare_last_two_weeks(sessions, reference_date="2026-12-24")
    assert moved_cmp.previous_total_min == 0.0
    assert moved_cmp.current_total_min == pytest.approx(135.0)


def test_last_two_iso_weeks_crosses_year_boundary() -> None:
    """Year transitions must follow ISO calendar week numbering."""
    assert last_two_iso_weeks("2027-01-03") == ["2026-W52", "2026-W53"]
    assert iso_week_key("2027-01-04") == "2027-W01"
    assert last_two_iso_weeks("2027-01-04") == ["2026-W53", "2027-W01"]


def test_weekly_totals_with_explicit_weeks() -> None:
    """Explicit week list enforces ordering and zero defaults."""
    sessions = [Session("Youssef", "2026-12-25", "natation", 30.0, 1.2)]
    totals = weekly_totals(sessions, weeks=["2026-W50", "2026-W51", "2026-W52"])
    assert totals == {
        "2026-W50": 0.0,
        "2026-W51": 0.0,
        "2026-W52": 30.0,
    }


def test_weekly_goal_status_tracks_done_and_remaining() -> None:
    """weekly_goal_status must compute done, remaining, percent, and achieved."""
    sessions = [
        Session("Sara", "2026-12-21", "course", 60.0, 10.0),
        Session("Sara", "2026-12-23", "vélo", 90.0, 40.0),
        Session("Sara", "2026-12-14", "natation", 40.0, 1.5),  # previous week
    ]
    progress = weekly_goal_status(sessions, goal_min=180.0, reference_date="2026-12-23")
    assert progress.week == "2026-W52"
    assert progress.done_min == pytest.approx(150.0)
    assert progress.remaining_min == pytest.approx(30.0)
    assert progress.progress_pct == pytest.approx(150.0 / 180.0 * 100.0)
    assert progress.achieved is False

    met = weekly_goal_status(sessions, goal_min=150.0, reference_date="2026-12-23")
    assert met.remaining_min == 0.0
    assert met.achieved is True


def test_weekly_goal_status_rejects_non_positive_goal() -> None:
    """Zero or negative weekly goal must raise ValueError."""
    with pytest.raises(ValueError, match="goal_min"):
        weekly_goal_status([], goal_min=0.0)


def test_consistency_flags_expected_rules() -> None:
    """Documented consistency rules must flag each suspicious condition."""
    sessions = [
        Session("Ali", "2026-12-20", "course", 20.0, 20.0),    # 60 km/h -> R01
        Session("Sara", "2026-12-21", "vélo", 45.0, 0.0),      # zero dist -> R02
        Session("Youssef", "2026-12-22", "course", 650.0, 10.0),  # > 600 min -> R03
        Session("Ali", "2026-12-23", "natation", 0.0, 1.0),    # dur <= 0 -> R04
        Session("Sara", "2026-12-24", "course", 30.0, -2.0),   # dist < 0 -> R05
        Session("Youssef", "2026-12-25", "natation", 400.0, 25.0),  # dist > 20 -> R06
    ]
    flags = find_suspicious_sessions(sessions)
    counts = summarize_flags_by_rule(flags)
    for rule_id in ("R01", "R02", "R03", "R04", "R05", "R06"):
        assert counts.get(rule_id, 0) >= 1

    # Same 30 km/h speed is fine for vélo, flagged for course
    assert check_session(Session("Ali", "2026-12-20", "vélo", 60.0, 30.0)) == []
    course_fast = check_session(Session("Ali", "2026-12-20", "course", 60.0, 50.0))
    assert any(flag.rule_id == "R01" for flag in course_fast)


def test_sample_sessions_csv_has_no_consistency_flags() -> None:
    """The teammate-generated baseline dataset should pass all consistency rules."""
    csv_path = Path(__file__).resolve().parent.parent / "data" / "sessions.csv"
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    sessions = [
        Session(
            athlete=r["athlete"],
            date=r["date"],
            activity=r["activity"],
            duration_min=float(r["duration_min"]),
            distance_km=float(r["distance_km"]),
        )
        for r in rows
    ]
    assert find_suspicious_sessions(sessions) == []
