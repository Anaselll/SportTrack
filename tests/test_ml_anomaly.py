"""Unit tests for the IsolationForest scorer in src/ml_anomaly.py."""

import csv
from pathlib import Path

from src.ml_anomaly import score_sessions
from src.models import Session


def _load_existing_sessions() -> list[Session]:
    """Load existing sessions from data/sessions.csv."""
    csv_path = Path(__file__).resolve().parent.parent / "data" / "sessions.csv"
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        return [
            Session(
                athlete=row["athlete"],
                date=row["date"],
                activity=row["activity"],
                duration_min=float(row["duration_min"]),
                distance_km=float(row["distance_km"]),
            )
            for row in csv.DictReader(handle)
        ]


def test_score_sessions_reproducibility() -> None:
    """Repeated calls with the same random_state must return identical results."""
    sessions = _load_existing_sessions()
    run_1 = score_sessions(sessions, contamination=0.08, random_state=42)
    run_2 = score_sessions(sessions, contamination=0.08, random_state=42)

    assert len(run_1) == len(sessions)
    assert [r.is_anomaly for r in run_1] == [r.is_anomaly for r in run_2]
    assert [r.score for r in run_1] == [r.score for r in run_2]


def test_score_sessions_zero_duration_does_not_crash() -> None:
    """Zero-duration session must be scored safely without ZeroDivisionError."""
    sessions = _load_existing_sessions() + [
        Session("Ali", "2026-12-24", "course", 0.0, 5.0),
    ]
    results = score_sessions(sessions, contamination=0.08, random_state=42)
    assert len(results) == len(sessions)
    assert results[-1].session.duration_min == 0.0
    assert results[-1].is_anomaly is False
    assert isinstance(results[-1].score, float)
