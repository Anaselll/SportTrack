"""Machine-learning anomaly detection for SportTrack using IsolationForest.

Evaluates sessions strictly within each activity type so speeds are never
compared across different sports. Does NOT import Streamlit.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from sklearn.ensemble import IsolationForest

from src.metrics import speed_kmh
from src.models import Session

_MIN_ACTIVITY_SAMPLES = 5


@dataclass(frozen=True)
class AnomalyResult:
    """Anomaly detection output for a single training session.

    Attributes:
        session: Evaluated Session instance.
        is_anomaly: True if IsolationForest flagged the session as an outlier.
        score: Decision function score (lower values indicate stronger anomalies).
        reason: Human-readable summary of the anomaly features.
    """

    session: Session
    is_anomaly: bool
    score: float
    reason: str


def _session_features(session: Session) -> list[float]:
    """Extract numeric features [duration_min, distance_km, speed_kmh] safely."""
    spd = speed_kmh(session)
    return [
        float(session.duration_min),
        float(session.distance_km),
        float(spd) if spd is not None else 0.0,
    ]


def score_sessions(
    sessions: Iterable[Session],
    *,
    contamination: float = 0.08,
    random_state: int = 42,
) -> list[AnomalyResult]:
    """Score sessions for anomalies using per-activity IsolationForest models.

    Args:
        sessions: Iterable of Session objects to score.
        contamination: Expected proportion of anomalies per activity.
        random_state: Seed for reproducible IsolationForest results.

    Returns:
        List of AnomalyResult objects aligned with the input session order.
    """
    session_list = list(sessions)
    if not session_list:
        return []

    results: list[AnomalyResult | None] = [None] * len(session_list)
    by_activity: dict[str, list[tuple[int, Session]]] = {}
    for idx, session in enumerate(session_list):
        by_activity.setdefault(session.activity, []).append((idx, session))

    for activity, indexed_items in by_activity.items():
        if len(indexed_items) < _MIN_ACTIVITY_SAMPLES:
            for idx, session in indexed_items:
                results[idx] = AnomalyResult(
                    session=session,
                    is_anomaly=False,
                    score=0.0,
                    reason=(
                        f"Échantillon insuffisant pour '{activity}' "
                        f"({len(indexed_items)} < {_MIN_ACTIVITY_SAMPLES})."
                    ),
                )
            continue

        features = [_session_features(s) for _, s in indexed_items]
        model = IsolationForest(
            contamination=contamination,
            random_state=random_state,
        )
        preds = model.fit_predict(features)
        scores = model.decision_function(features)

        for (idx, session), pred, score in zip(indexed_items, preds, scores):
            is_anom = bool(pred == -1)
            spd = speed_kmh(session)
            spd_txt = f"{spd:.1f} km/h" if spd is not None else "vitesse N/A"
            reason = (
                f"Profil atypique en {activity} "
                f"({session.duration_min:.0f} min, {session.distance_km:.1f} km, {spd_txt}, "
                f"score={float(score):.3f})."
            )
            results[idx] = AnomalyResult(
                session=session,
                is_anomaly=is_anom,
                score=float(score),
                reason=reason,
            )

    return [r for r in results if r is not None]


def evaluate_on_injected(
    base_sessions: Iterable[Session],
    injected_anomalies: Iterable[Session],
    *,
    contamination: float = 0.1,
    random_state: int = 42,
) -> dict[str, float | int]:
    """Evaluate IsolationForest recall and precision using injected anomalies.

    Args:
        base_sessions: Normal baseline sessions.
        injected_anomalies: Known synthetic anomalies to inject during scoring.
        contamination: Expected anomaly proportion passed to ``score_sessions``.
        random_state: Seed for reproducibility.

    Returns:
        Dictionary with ``recall``, ``precision``, ``detected``, and
        ``total_injected`` metrics.
    """
    base_list = list(base_sessions)
    injected_list = list(injected_anomalies)
    if not injected_list:
        return {
            "recall": 1.0,
            "precision": 1.0,
            "detected": 0,
            "total_injected": 0,
        }

    combined = base_list + injected_list
    scored = score_sessions(
        combined,
        contamination=contamination,
        random_state=random_state,
    )

    injected_results = scored[len(base_list) :]
    detected = sum(1 for r in injected_results if r.is_anomaly)
    total_flagged = sum(1 for r in scored if r.is_anomaly)

    recall = detected / len(injected_list)
    precision = detected / total_flagged if total_flagged > 0 else 0.0

    return {
        "recall": recall,
        "precision": precision,
        "detected": detected,
        "total_injected": len(injected_list),
    }
