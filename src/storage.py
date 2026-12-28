"""CSV persistence for SportTrack sessions.

Provides ``load_sessions(path)`` and ``save_sessions(sessions, path)`` without
importing Streamlit. Dates remain ISO strings (YYYY-MM-DD) and durations remain
in minutes.
"""

from collections.abc import Iterable
import csv
import os
from pathlib import Path
import tempfile

from src.models import Session
from src.validation import validate_session

CSV_FIELDNAMES: tuple[str, ...] = (
    "athlete",
    "date",
    "activity",
    "duration_min",
    "distance_km",
)

DEFAULT_SESSIONS_PATH = Path("data/sessions.csv")


def load_sessions(path: str | Path) -> list[Session]:
    """Load Session records from a CSV file.

    Records are intentionally not rejected by ``validate_session`` on load so
    that potentially inconsistent rows can still be inspected and flagged by
    ``src.consistency``.

    Args:
        path: Path to the source CSV file.

    Returns:
        List of Session instances loaded from the file.

    Raises:
        FileNotFoundError: If ``path`` does not exist.
        ValueError: If required CSV columns are missing or numeric values are invalid.
    """
    csv_path = Path(path)
    if not csv_path.exists():
        raise FileNotFoundError(f"Sessions CSV not found: {csv_path}")

    sessions: list[Session] = []
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            return []

        missing = [col for col in CSV_FIELDNAMES if col not in reader.fieldnames]
        if missing:
            raise ValueError(
                f"CSV file {csv_path} is missing required columns: {missing}"
            )

        for row_num, row in enumerate(reader, start=2):
            if not any((value or "").strip() for value in row.values()):
                continue
            try:
                duration_min = float(row["duration_min"])
                distance_km = float(row["distance_km"])
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"Invalid numeric value at CSV row {row_num}: {row!r}"
                ) from exc

            sessions.append(
                Session(
                    athlete=row["athlete"].strip(),
                    date=row["date"].strip(),
                    activity=row["activity"].strip(),
                    duration_min=duration_min,
                    distance_km=distance_km,
                )
            )

    return sessions


def save_sessions(
    sessions: Iterable[Session],
    path: str | Path,
    *,
    validate: bool = False,
) -> Path:
    """Save Session records atomically to a CSV file.

    Args:
        sessions: Iterable of Session instances to serialize.
        path: Destination CSV file path.
        validate: If True, validate each session with ``validate_session`` first.

    Returns:
        Resolved ``Path`` of the written CSV file.
    """
    session_list = list(sessions)
    if validate:
        for session in session_list:
            validate_session(session)

    csv_path = Path(path)
    csv_path.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp_name = tempfile.mkstemp(
        dir=csv_path.parent,
        prefix=".sessions_",
        suffix=".tmp",
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=CSV_FIELDNAMES)
            writer.writeheader()
            for session in session_list:
                writer.writerow(
                    {
                        "athlete": session.athlete,
                        "date": session.date,
                        "activity": session.activity,
                        "duration_min": session.duration_min,
                        "distance_km": session.distance_km,
                    }
                )
        os.replace(tmp_path, csv_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise

    return csv_path
