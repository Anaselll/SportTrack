"""Predict anomalies on data/sessions.csv using models/isolation.joblib."""

import csv
from pathlib import Path
import sys

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.ml_isolation import (
    DEFAULT_BASELINE_PATH,
    DEFAULT_MODEL_PATH,
    get_threshold,
    is_anomaly,
    load_models,
    score_session,
)
from src.models import ACTIVITIES, Session

SESSIONS_CSV_PATH = PROJECT_ROOT / "data" / "sessions.csv"


def _load_csv_sessions(path: Path) -> list[Session]:
    """Load Session instances from data/sessions.csv."""
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [
            Session(
                athlete=row["athlete"].strip(),
                date=row["date"].strip(),
                activity=row["activity"].strip(),
                duration_min=float(row["duration_min"]),
                distance_km=float(row["distance_km"]),
            )
            for row in csv.DictReader(handle)
        ]


def main() -> None:
    """Predict all rows in data/sessions.csv and print threshold and summary."""
    bundle = load_models(
        path=PROJECT_ROOT / DEFAULT_MODEL_PATH,
        baseline_path=PROJECT_ROOT / DEFAULT_BASELINE_PATH,
    )
    threshold = get_threshold(bundle)
    print(f"Threshold (2nd percentile of baseline): {threshold:.6f}\n")

    sessions = _load_csv_sessions(SESSIONS_CSV_PATH)
    flags_per_activity: dict[str, int] = {act: 0 for act in ACTIVITIES}
    scores: list[float] = []

    for session in sessions:
        score = score_session(bundle, session)
        flagged = is_anomaly(bundle, session)
        if score is not None:
            scores.append(score)
        flag_str = "yes" if flagged else "no"
        score_str = f"{score:.4f}" if score is not None else "N/A"
        print(
            f"{session.athlete:<8} | {session.date} | {session.activity:<8} | "
            f"score={score_str} | flag={flag_str}"
        )
        if flagged:
            flags_per_activity[session.activity] = (
                flags_per_activity.get(session.activity, 0) + 1
            )

    total_flags = sum(flags_per_activity.values())
    print("\nFlags per activity:")
    for activity, count in flags_per_activity.items():
        print(f"  {activity}: {count}")
    print(f"Total flags: {total_flags} / {len(sessions)}")

    if scores:
        print(
            f"\nScore distribution (min / median / max): "
            f"{min(scores):.4f} / {float(np.median(scores)):.4f} / {max(scores):.4f}"
        )


if __name__ == "__main__":
    main()
