"""Generate 60 realistic sample sessions for SportTrack and save to SQLite."""

import csv
from datetime import date, timedelta
from pathlib import Path
import random
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.models import ACTIVITIES, Session
from src.storage import save_sessions
from src.validation import validate_session

ATHLETES: tuple[str, ...] = ("Ali", "Sara", "Youssef")
SESSIONS_PER_ATHLETE = 20
START_DATE = date(2026, 10, 1)
END_DATE = date(2026, 12, 26)

_ACTIVITY_RANGES: dict[str, tuple[tuple[int, int], tuple[float, float]]] = {
    "course": ((25, 75), (8.5, 13.5)),
    "vélo": ((40, 120), (20.0, 32.0)),
    "natation": ((25, 60), (1.8, 3.2)),
}


def generate_sessions(seed: int = 42) -> list[Session]:
    """Generate 60 validated training sessions across 3 athletes from Oct to Dec 2026.

    Args:
        seed: Random seed for reproducible session generation.

    Returns:
        A list of 60 validated Session objects sorted by date and athlete.
    """
    rng = random.Random(seed)
    total_days = (END_DATE - START_DATE).days
    sessions: list[Session] = []

    for athlete in ATHLETES:
        # Ensure each athlete has a balanced mix of all three activities.
        activities = [ACTIVITIES[i % len(ACTIVITIES)] for i in range(SESSIONS_PER_ATHLETE)]
        rng.shuffle(activities)

        day_offsets = sorted(rng.sample(range(total_days + 1), SESSIONS_PER_ATHLETE))
        for idx, offset in enumerate(day_offsets):
            activity = activities[idx]
            (min_dur, max_dur), (min_spd, max_spd) = _ACTIVITY_RANGES[activity]

            # Add slight upward progression over the 20 sessions.
            progress_factor = idx / max(SESSIONS_PER_ATHLETE - 1, 1)
            duration_min = float(rng.randint(min_dur, max_dur))
            base_speed = rng.uniform(min_spd, max_spd)
            speed_kmh = base_speed * (0.95 + 0.10 * progress_factor)
            distance_km = round((duration_min / 60.0) * speed_kmh, 2)

            session = Session(
                athlete=athlete,
                date=(START_DATE + timedelta(days=offset)).isoformat(),
                activity=activity,
                duration_min=duration_min,
                distance_km=distance_km,
            )
            validate_session(session)
            sessions.append(session)

    sessions.sort(key=lambda s: (s.date, s.athlete))
    return sessions


def write_sessions_csv(sessions: list[Session], output_path: Path) -> None:
    """Write a list of Session objects to a CSV file.

    Args:
        sessions: Validated Session instances to serialize.
        output_path: Destination CSV file path.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as handle:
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


def main() -> None:
    """Generate sample sessions and persist them to data/sporttrack.db."""
    db_path = PROJECT_ROOT / "data" / "sporttrack.db"
    sessions = generate_sessions()
    save_sessions(sessions, db_path, validate=True)
    print(f"Generated {len(sessions)} sessions -> {db_path}")


if __name__ == "__main__":
    main()
