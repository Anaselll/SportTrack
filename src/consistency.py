"""Consistency checks for SportTrack sessions.

Implements the documented rules in ``docs/consistency_rules.md`` without
importing Streamlit. Speed and distance thresholds are strictly per activity
so speeds are never compared across different activities.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from src.metrics import speed_kmh
from src.models import Session

# Thresholds matching docs/consistency_rules.md
MAX_SPEED_KMH: dict[str, float] = {
    "course": 45.0,
    "vélo": 60.0,
    "natation": 10.0,
}

MAX_DURATION_MIN: float = 600.0

MAX_DISTANCE_KM: dict[str, float] = {
    "course": 100.0,
    "vélo": 300.0,
    "natation": 20.0,
}

RULES_DOC_PATH = "docs/consistency_rules.md"


@dataclass(frozen=True)
class ConsistencyFlag:
    """Represents one consistency rule violation for a session.

    Attributes:
        session: The flagged Session instance.
        rule_id: Documented rule identifier (e.g. ``"R01"``).
        rule_name: Short machine-friendly rule name.
        reason: Human-readable explanation with observed value and threshold.
        index: Optional position of the session in the checked sequence.
    """

    session: Session
    rule_id: str
    rule_name: str
    reason: str
    index: int | None = None


def check_session(session: Session, index: int | None = None) -> list[ConsistencyFlag]:
    """Check a single session against all rules in ``docs/consistency_rules.md``.

    Args:
        session: The Session to inspect.
        index: Optional index in the caller's session collection.

    Returns:
        A list of ConsistencyFlag objects for every broken rule (empty if clean).
    """
    flags: list[ConsistencyFlag] = []

    # R04 — Non-positive duration
    if session.duration_min <= 0:
        flags.append(
            ConsistencyFlag(
                session=session,
                rule_id="R04",
                rule_name="non_positive_duration",
                reason=f"Duration is {session.duration_min:g} min (must be > 0 min).",
                index=index,
            )
        )

    # R05 — Negative distance
    if session.distance_km < 0:
        flags.append(
            ConsistencyFlag(
                session=session,
                rule_id="R05",
                rule_name="negative_distance",
                reason=f"Distance is {session.distance_km:g} km (must be >= 0 km).",
                index=index,
            )
        )

    # R02 — Zero distance with positive duration
    if session.distance_km == 0 and session.duration_min > 0:
        flags.append(
            ConsistencyFlag(
                session=session,
                rule_id="R02",
                rule_name="zero_distance_with_duration",
                reason=(
                    f"Distance is 0 km with positive duration "
                    f"({session.duration_min:g} min)."
                ),
                index=index,
            )
        )

    # R03 — Excessive duration
    if session.duration_min > MAX_DURATION_MIN:
        flags.append(
            ConsistencyFlag(
                session=session,
                rule_id="R03",
                rule_name="excessive_duration",
                reason=(
                    f"Duration is {session.duration_min:g} min "
                    f"(above {MAX_DURATION_MIN:g} min limit)."
                ),
                index=index,
            )
        )

    # R01 — Excessive speed for activity (activity-specific threshold only)
    speed_limit = MAX_SPEED_KMH.get(session.activity)
    spd = speed_kmh(session)
    if speed_limit is not None and spd is not None and spd > speed_limit:
        flags.append(
            ConsistencyFlag(
                session=session,
                rule_id="R01",
                rule_name="max_speed_exceeded",
                reason=(
                    f"Speed is {spd:.1f} km/h for '{session.activity}' "
                    f"(above {speed_limit:g} km/h limit)."
                ),
                index=index,
            )
        )

    # R06 — Excessive distance for activity (activity-specific threshold only)
    distance_limit = MAX_DISTANCE_KM.get(session.activity)
    if distance_limit is not None and session.distance_km > distance_limit:
        flags.append(
            ConsistencyFlag(
                session=session,
                rule_id="R06",
                rule_name="max_distance_exceeded",
                reason=(
                    f"Distance is {session.distance_km:g} km for '{session.activity}' "
                    f"(above {distance_limit:g} km limit)."
                ),
                index=index,
            )
        )

    return flags


def find_suspicious_sessions(sessions: Iterable[Session]) -> list[ConsistencyFlag]:
    """Return every consistency rule violation across the given sessions.

    Args:
        sessions: An iterable of Session instances.

    Returns:
        List of ConsistencyFlag entries preserving input order.
    """
    all_flags: list[ConsistencyFlag] = []
    for idx, session in enumerate(sessions):
        all_flags.extend(check_session(session, index=idx))
    return all_flags


def summarize_flags_by_rule(flags: Iterable[ConsistencyFlag]) -> dict[str, int]:
    """Count flagged violations grouped by rule ID.

    Args:
        flags: Iterable of ConsistencyFlag entries.

    Returns:
        Dictionary mapping ``rule_id`` to the number of violations.
    """
    counts: dict[str, int] = {}
    for flag in flags:
        counts[flag.rule_id] = counts.get(flag.rule_id, 0) + 1
    return dict(sorted(counts.items()))
