"""Unsupervised IsolationForest anomaly detector trained on normal baseline sessions.

Builds one IsolationForest per activity using [speed_kmh, duration_min, distance_km]
and derives the anomaly threshold as the 2nd percentile of baseline score_samples.
Does NOT import Streamlit.
"""

import csv
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest

from src.metrics import speed_kmh
from src.models import Session

DEFAULT_BASELINE_PATH = Path("data/normal_baseline.csv")
DEFAULT_MODEL_PATH = Path("models/isolation.joblib")
BASELINE_PERCENTILE = 2.0

ModelBundle = dict[str, Any]


def _load_sessions_from_csv(path: str | Path) -> list[Session]:
    """Load Session records from a CSV file."""
    csv_path = Path(path)
    if not csv_path.exists():
        raise FileNotFoundError(f"Baseline CSV not found: {csv_path}")

    sessions: list[Session] = []
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            sessions.append(
                Session(
                    athlete=row["athlete"].strip(),
                    date=row["date"].strip(),
                    activity=row["activity"].strip(),
                    duration_min=float(row["duration_min"]),
                    distance_km=float(row["distance_km"]),
                )
            )
    return sessions


def _session_features(session: Session) -> list[float] | None:
    """Return [speed_kmh, duration_min, distance_km] or None if speed is undefined."""
    spd = speed_kmh(session)
    if spd is None:
        return None
    return [float(spd), float(session.duration_min), float(session.distance_km)]


def fit_baseline(
    path: str | Path = DEFAULT_BASELINE_PATH,
) -> ModelBundle:
    """Load normal_baseline.csv, fit per-activity models, and compute threshold.

    Skips any zero-duration rows. Scores all baseline sessions with
    ``score_samples`` and sets ``threshold = np.percentile(scores, 2)``.

    Args:
        path: Path to the baseline CSV file.

    Returns:
        Dictionary containing ``{"models": dict[str, IsolationForest], "threshold": float}``.
    """
    sessions = _load_sessions_from_csv(path)
    features_by_activity: dict[str, list[list[float]]] = {}
    for session in sessions:
        features = _session_features(session)
        if features is None:
            continue
        features_by_activity.setdefault(session.activity, []).append(features)

    models: dict[str, IsolationForest] = {}
    baseline_scores: list[float] = []
    for activity, feature_rows in features_by_activity.items():
        clf = IsolationForest(
            n_estimators=200,
            random_state=42,
        )
        clf.fit(feature_rows)
        models[activity] = clf
        baseline_scores.extend(float(s) for s in clf.score_samples(feature_rows))

    threshold = float(np.percentile(baseline_scores, BASELINE_PERCENTILE))
    return {"models": models, "threshold": threshold}


def get_threshold(bundle: ModelBundle) -> float:
    """Return the stored anomaly score threshold from a fitted model bundle."""
    return float(bundle["threshold"])


def score_session(bundle: ModelBundle, session: Session) -> float | None:
    """Return IsolationForest score_samples value, or None if not scorable."""
    features = _session_features(session)
    if features is None:
        return None
    models: dict[str, IsolationForest] = bundle["models"]
    clf = models.get(session.activity)
    if clf is None:
        return None
    return float(clf.score_samples([features])[0])


def is_anomaly(bundle: ModelBundle, session: Session) -> bool | None:
    """Return True when score < threshold, False otherwise, None if not scorable."""
    score = score_session(bundle, session)
    if score is None:
        return None
    return bool(score < get_threshold(bundle))


def save_models(
    bundle: ModelBundle,
    path: str | Path = DEFAULT_MODEL_PATH,
) -> Path:
    """Persist fitted models and threshold using joblib."""
    model_path = Path(path)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, model_path)
    return model_path


def load_models(
    path: str | Path = DEFAULT_MODEL_PATH,
    baseline_path: str | Path = DEFAULT_BASELINE_PATH,
) -> ModelBundle:
    """Load fitted model bundle from joblib, or fit from baseline and save if missing."""
    model_path = Path(path)
    if model_path.exists():
        loaded = joblib.load(model_path)
        if isinstance(loaded, dict) and "models" in loaded and "threshold" in loaded:
            return loaded

    bundle = fit_baseline(baseline_path)
    save_models(bundle, model_path)
    return bundle
