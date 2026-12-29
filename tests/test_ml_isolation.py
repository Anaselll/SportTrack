"""Tests for the WHO-based IsolationForest baseline and 2nd-percentile threshold."""

import csv
from pathlib import Path

import numpy as np

from scripts.build_normal_baseline import (
    DEFAULT_BASELINE_PATH,
    build_normal_baseline,
    write_baseline_csv,
)
from src.ml_isolation import (
    DEFAULT_MODEL_PATH,
    fit_baseline,
    get_threshold,
    is_anomaly,
    load_models,
    score_session,
)
from src.models import ACTIVITIES, Session


def test_baseline_has_200_valid_rows() -> None:
    """data/normal_baseline.csv must have exactly 200 rows with allowed activities."""
    baseline_path = Path(__file__).resolve().parent.parent / DEFAULT_BASELINE_PATH
    assert baseline_path.exists()

    with baseline_path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    assert len(rows) == 200
    assert all(row["activity"] in ACTIVITIES for row in rows)
    assert "label" not in rows[0]


def test_baseline_generation_is_reproducible(tmp_path: Path) -> None:
    """Same seed must produce identical baseline CSV file contents."""
    file_a = tmp_path / "baseline_a.csv"
    file_b = tmp_path / "baseline_b.csv"

    write_baseline_csv(build_normal_baseline(seed=0), file_a)
    write_baseline_csv(build_normal_baseline(seed=0), file_b)

    assert file_a.read_text(encoding="utf-8") == file_b.read_text(encoding="utf-8")


def test_threshold_matches_2nd_percentile_of_baseline() -> None:
    """Stored threshold must equal the 2nd percentile of baseline score_samples."""
    root = Path(__file__).resolve().parent.parent
    bundle = fit_baseline(root / DEFAULT_BASELINE_PATH)

    with (root / DEFAULT_BASELINE_PATH).open("r", encoding="utf-8", newline="") as handle:
        baseline_sessions = [
            Session(
                athlete=row["athlete"],
                date=row["date"],
                activity=row["activity"],
                duration_min=float(row["duration_min"]),
                distance_km=float(row["distance_km"]),
            )
            for row in csv.DictReader(handle)
        ]

    scores = [score_session(bundle, s) for s in baseline_sessions]
    assert all(sc is not None for sc in scores)
    expected_threshold = float(np.percentile([sc for sc in scores if sc is not None], 2.0))
    assert get_threshold(bundle) == expected_threshold


def test_zero_duration_returns_none_without_crash() -> None:
    """Zero-duration session must return None from score_session and is_anomaly."""
    bundle = fit_baseline(DEFAULT_BASELINE_PATH)
    zero_session = Session("Ali", "2026-12-20", "course", 0.0, 5.0)

    assert score_session(bundle, zero_session) is None
    assert is_anomaly(bundle, zero_session) is None


def test_typical_course_session_is_not_flagged() -> None:
    """A typical 10 km in 60 min course session must not be flagged."""
    bundle = fit_baseline(DEFAULT_BASELINE_PATH)
    typical = Session("Youssef", "2026-12-23", "course", 60.0, 10.0)
    assert is_anomaly(bundle, typical) is False


def test_predict_existing_60_sessions_uses_threshold() -> None:
    """Saved models/isolation.joblib must flag sessions iff score < threshold."""
    root = Path(__file__).resolve().parent.parent
    bundle = load_models(
        path=root / DEFAULT_MODEL_PATH,
        baseline_path=root / DEFAULT_BASELINE_PATH,
    )
    threshold = get_threshold(bundle)

    with (root / "data" / "sessions.csv").open("r", encoding="utf-8", newline="") as handle:
        sessions = [
            Session(
                athlete=row["athlete"],
                date=row["date"],
                activity=row["activity"],
                duration_min=float(row["duration_min"]),
                distance_km=float(row["distance_km"]),
            )
            for row in csv.DictReader(handle)
        ]

    assert len(sessions) == 60
    for session in sessions:
        sc = score_session(bundle, session)
        flag = is_anomaly(bundle, session)
        assert isinstance(sc, float)
        assert flag is (sc < threshold)
