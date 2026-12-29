"""Predict anomalies on data/sessions.csv using the baseline IsolationForest models."""

import csv
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.consistency import check_session
from src.ml_isolation import (
    DEFAULT_BASELINE_PATH,
    DEFAULT_MODEL_PATH,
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
    """Score all sessions in data/sessions.csv and print per-activity summary."""
    models = load_models(
        path=PROJECT_ROOT / DEFAULT_MODEL_PATH,
        baseline_path=PROJECT_ROOT / DEFAULT_BASELINE_PATH,
    )
    sessions = _load_csv_sessions(SESSIONS_CSV_PATH)

    flags_per_activity: dict[str, int] = {act: 0 for act in ACTIVITIES}
    rule_overlap: list[tuple[Session, list[str]]] = []

    for session in sessions:
        score = score_session(models, session)
        flagged = is_anomaly(models, session)
        flag_str = "ANOMALY" if flagged else "OK"
        score_str = f"{score:.4f}" if score is not None else "N/A"
        print(
            f"{session.athlete:<8} | {session.date} | {session.activity:<8} | "
            f"score={score_str} | {flag_str}"
        )
        if flagged:
            flags_per_activity[session.activity] = (
                flags_per_activity.get(session.activity, 0) + 1
            )
            rule_ids = [f.rule_id for f in check_session(session)]
            if rule_ids:
                rule_overlap.append((session, rule_ids))

    print("\nSummary flags per activity:")
    for activity, count in flags_per_activity.items():
        print(f"  {activity}: {count}")

    print("\nFlagged sessions also failing consistency.py rules:")
    if not rule_overlap:
        print("  None")
    else:
        for session, rule_ids in rule_overlap:
            print(
                f"  {session.athlete} | {session.date} | {session.activity} | "
                f"rules={','.join(rule_ids)}"
            )


if __name__ == "__main__":
    main()
