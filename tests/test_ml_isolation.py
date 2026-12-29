"""Tests for the WHO-based IsolationForest baseline and anomaly detector."""

import csv
from pathlib import Path

from scripts.build_normal_baseline import (
    DEFAULT_BASELINE_PATH,
    build_normal_baseline,
    write_baseline_csv,
)
from src.ml_isolation import fit_baseline, is_anomaly, score_session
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


def test_zero_duration_returns_none_without_crash() -> None:
    """Zero-duration session must return None from score_session and is_anomaly."""
    models = fit_baseline(DEFAULT_BASELINE_PATH)
    zero_session = Session("Ali", "2026-12-20", "course", 0.0, 5.0)

    assert score_session(models, zero_session) is None
    assert is_anomaly(models, zero_session) is None


def test_injected_133kmh_course_is_flagged() -> None:
    """133 km/h course session (45 min, 100 km) must be flagged."""
    models = fit_baseline(DEFAULT_BASELINE_PATH)
    injected = Session("Ali", "2026-12-21", "course", 45.0, 100.0)
    assert is_anomaly(models, injected) is True


def test_injected_40km_at_53kmh_course_is_flagged() -> None:
    """40 km at 53 km/h course session must be flagged."""
    models = fit_baseline(DEFAULT_BASELINE_PATH)
    duration_min = (40.0 / 53.0) * 60.0
    injected = Session("Sara", "2026-12-22", "course", duration_min, 40.0)
    assert is_anomaly(models, injected) is True


def test_typical_course_session_is_not_flagged() -> None:
    """A typical 10 km in 60 min course session must not be flagged."""
    models = fit_baseline(DEFAULT_BASELINE_PATH)
    typical = Session("Youssef", "2026-12-23", "course", 60.0, 10.0)
    assert is_anomaly(models, typical) is False
