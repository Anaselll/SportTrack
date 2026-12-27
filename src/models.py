"""Data models and constants for SportTrack."""

from dataclasses import dataclass

ACTIVITIES: list[str] = ["course", "vélo", "natation"]

UNITS: dict[str, str] = {
    "duration_min": "min",
    "distance_km": "km",
    "speed": "km/h",
}


@dataclass
class Session:
    """Represents a single sports training session.

    Attributes:
        athlete: Name of the athlete.
        date: Session date as an ISO 8601 string (YYYY-MM-DD).
        activity: Activity type; must be one of ACTIVITIES.
        duration_min: Session duration in minutes.
        distance_km: Distance covered in kilometers.
    """

    athlete: str
    date: str
    activity: str
    duration_min: float
    distance_km: float
