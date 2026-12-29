"""Generate 200 normal baseline training sessions following docs/baseline_rules.md."""

import csv
from datetime import date, timedelta
from pathlib import Path
import random
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.models import ACTIVITIES, Session
from src.validation import validate_session

ATHLETES: tuple[str, ...] = ("Ali", "Sara", "Youssef")
TOTAL_SESSIONS = 200
DEFAULT_SEED = 0
DEFAULT_BASELINE_PATH = PROJECT_ROOT / "data" / "normal_baseline.csv"

_SPEED_RANGES_KMH: dict[str, tuple[float, float]] = {
    "course": (8.0, 13.0),
    "vélo": (18.0, 35.0),
    "natation": (1.5, 3.5),
}
_DURATION_RANGE_MIN: tuple[int, int] = (20, 120)
_START_DATE = date(2026, 7, 1)
_TOTAL_DAYS = 180


def build_normal_baseline(seed: int = DEFAULT_SEED) -> list[Session]:
    """Generate 200 normal training sessions using WHO-guided weekly volumes.

    Args:
        seed: Random seed for reproducible generation.

    Returns:
        List of 200 validated Session objects sorted by date and athlete.
    """
    rng = random.Random(seed)
    sessions: list[Session] = []

    for idx in range(TOTAL_SESSIONS):
        athlete = ATHLETES[idx % len(ATHLETES)]
        activity = ACTIVITIES[idx % len(ACTIVITIES)]
        day_offset = rng.randint(0, _TOTAL_DAYS)
        session_date = (_START_DATE + timedelta(days=day_offset)).isoformat()

        min_dur, max_dur = _DURATION_RANGE_MIN
        duration_min = float(rng.randint(min_dur, max_dur))
        min_spd, max_spd = _SPEED_RANGES_KMH[activity]
        speed_kmh = rng.uniform(min_spd, max_spd)
        distance_km = round(speed_kmh * duration_min / 60.0, 2)

        session = Session(
            athlete=athlete,
            date=session_date,
            activity=activity,
            duration_min=duration_min,
            distance_km=distance_km,
        )
        validate_session(session)
        sessions.append(session)

    sessions.sort(key=lambda s: (s.date, s.athlete, s.activity))
    return sessions


def write_baseline_csv(
    sessions: list[Session],
    output_path: Path = DEFAULT_BASELINE_PATH,
) -> Path:
    """Write baseline sessions to CSV without any label column."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["athlete", "date", "activity", "duration_min", "distance_km"])
        for session in sessions:
            writer.writerow(
                [
                    session.athlete,
                    session.date,
                    session.activity,
                    session.duration_min,
                    session.distance_km,
                ]
            )
    return output_path


def main() -> None:
    """Generate 200 normal baseline sessions and write data/normal_baseline.csv."""
    sessions = build_normal_baseline(seed=DEFAULT_SEED)
    out = write_baseline_csv(sessions, DEFAULT_BASELINE_PATH)
    print(f"Generated {len(sessions)} normal baseline sessions -> {out}")


if __name__ == "__main__":
    main()
