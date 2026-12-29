"""Tests for the IsolationForest anomaly detector in src/ml_anomaly.py."""

from scripts.generate_sessions import generate_sessions
from src.ml_anomaly import evaluate_on_injected, score_sessions
from src.models import Session

INJECTED_ANOMALIES: list[Session] = [
    Session("Ali", "2026-12-20", "course", 20.0, 25.0),     # 75 km/h running
    Session("Sara", "2026-12-21", "vélo", 25.0, 60.0),      # 144 km/h cycling
    Session("Youssef", "2026-12-22", "natation", 15.0, 8.0),  # 32 km/h swimming
    Session("Ali", "2026-12-23", "course", 480.0, 2.0),     # 8h for 2 km
]


def test_evaluate_on_injected_recall() -> None:
    """IsolationForest must achieve strong recall on injected anomalies."""
    base_sessions = generate_sessions()
    metrics = evaluate_on_injected(
        base_sessions,
        INJECTED_ANOMALIES,
        contamination=0.1,
        random_state=42,
    )
    assert metrics["total_injected"] == len(INJECTED_ANOMALIES)
    assert metrics["detected"] >= 3
    assert metrics["recall"] >= 0.75


def test_score_sessions_reproducibility() -> None:
    """Repeated calls with the same random_state must return identical results."""
    sessions = generate_sessions() + INJECTED_ANOMALIES
    run_1 = score_sessions(sessions, contamination=0.08, random_state=42)
    run_2 = score_sessions(sessions, contamination=0.08, random_state=42)

    assert len(run_1) == len(sessions)
    assert [r.is_anomaly for r in run_1] == [r.is_anomaly for r in run_2]
    assert [r.score for r in run_1] == [r.score for r in run_2]


def test_score_sessions_zero_duration_does_not_crash() -> None:
    """Zero-duration sessions must be scored safely without ZeroDivisionError."""
    sessions = generate_sessions() + [
        Session("Ali", "2026-12-24", "course", 0.0, 5.0),
    ]
    results = score_sessions(sessions, contamination=0.08, random_state=42)
    assert len(results) == len(sessions)
    assert results[-1].session.duration_min == 0.0
    assert isinstance(results[-1].is_anomaly, bool)
    assert isinstance(results[-1].score, float)
