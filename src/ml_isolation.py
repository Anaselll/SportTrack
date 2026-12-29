"""Unsupervised IsolationForest anomaly detector trained on normal baseline sessions.

Builds one IsolationForest per activity using [speed_kmh, duration_min, distance_km].
Does NOT import Streamlit.
"""

import csv
from pathlib import Path

import joblib
from sklearn.ensemble import IsolationForest

from src.metrics import speed_kmh
from src.models import Session

DEFAULT_BASELINE_PATH = Path("data/normal_baseline.csv")
DEFAULT_MODEL_PATH = Path("models/isolation.joblib")

ModelStore = dict[str, IsolationForest] | IsolationForest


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


def _resolve_model(model: ModelStore, activity: str) -> IsolationForest | None:
    """Resolve the IsolationForest for a given activity."""
    if isinstance(model, dict):
        return model.get(activity)
    return model


def fit_baseline(
    path: str | Path = DEFAULT_BASELINE_PATH,
) -> dict[str, IsolationForest]:
    """Load normal_baseline.csv and fit one IsolationForest per activity.

    Skips any zero-duration (non-scorable) rows.

    Args:
        path: Path to the baseline CSV file.

    Returns:
        Dictionary mapping each activity to its fitted IsolationForest model.
    """
    sessions = _load_sessions_from_csv(path)
    features_by_activity: dict[str, list[list[float]]] = {}
    for session in sessions:
        features = _session_features(session)
        if features is None:
            continue
        features_by_activity.setdefault(session.activity, []).append(features)

    models: dict[str, IsolationForest] = {}
    for activity, feature_rows in features_by_activity.items():
        clf = IsolationForest(
            n_estimators=200,
            contamination="auto",
            random_state=42,
        )
        clf.fit(feature_rows)
        models[activity] = clf
    return models


def score_session(model: ModelStore, session: Session) -> float | None:
    """Return IsolationForest score_samples value, or None if not scorable."""
    features = _session_features(session)
    if features is None:
        return None
    clf = _resolve_model(model, session.activity)
    if clf is None:
        return None
    return float(clf.score_samples([features])[0])


def is_anomaly(model: ModelStore, session: Session) -> bool | None:
    """Return True if IsolationForest predicts -1, False if 1, None if not scorable."""
    features = _session_features(session)
    if features is None:
        return None
    clf = _resolve_model(model, session.activity)
    if clf is None:
        return None
    return bool(clf.predict([features])[0] == -1)


def save_models(
    models: ModelStore,
    path: str | Path = DEFAULT_MODEL_PATH,
) -> Path:
    """Persist fitted IsolationForest models using joblib."""
    model_path = Path(path)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(models, model_path)
    return model_path


def load_models(
    path: str | Path = DEFAULT_MODEL_PATH,
    baseline_path: str | Path = DEFAULT_BASELINE_PATH,
) -> dict[str, IsolationForest]:
    """Load fitted models from joblib, or fit from baseline and save if missing."""
    model_path = Path(path)
    if model_path.exists():
        return joblib.load(model_path)

    models = fit_baseline(baseline_path)
    save_models(models, model_path)
    return models
