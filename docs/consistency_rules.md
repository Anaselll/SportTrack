# SportTrack Consistency Rules

This document defines the rules used by `src/consistency.py` to flag suspicious
or inconsistent training sessions. Speeds are **never** compared across
different activities; every speed or distance threshold is defined per activity.

All dates remain ISO 8601 strings (`YYYY-MM-DD`) and all durations remain in
minutes.

---

## R01 — Excessive speed for activity (`max_speed_exceeded`)

- **Condition:** Average speed (`speed_kmh(session)`) exceeds the maximum
  plausible average speed for that specific activity:
  - `course`: `> 45.0 km/h`
  - `vélo`: `> 60.0 km/h`
  - `natation`: `> 10.0 km/h`
- **Rationale:** Above these thresholds, a session almost certainly contains a
  GPS spike, unit confusion (e.g., meters vs. kilometers), or wrong activity
  label.
- **Example:** A `course` session covering `15 km` in `15 min` yields
  `60.0 km/h` (`> 45.0 km/h`) and is flagged under `R01`.

---

## R02 — Zero distance with positive duration (`zero_distance_with_duration`)

- **Condition:** `distance_km == 0` and `duration_min > 0`.
- **Rationale:** A timed outdoor/distance session with zero recorded distance
  usually indicates a missing sensor reading or an incomplete entry.
- **Example:** A `vélo` session with `duration_min = 45` and `distance_km = 0`
  is flagged under `R02`.

---

## R03 — Excessive duration (`excessive_duration`)

- **Condition:** `duration_min > 600` (strictly above 600 minutes / 10 hours).
- **Rationale:** Single sessions longer than 10 hours are rare outside ultra
  events and typically mean a stopwatch was left running or hours were entered
  incorrectly.
- **Example:** A `course` session with `duration_min = 650` is flagged under
  `R03`.

---

## R04 — Non-positive duration (`non_positive_duration`)

- **Condition:** `duration_min <= 0`.
- **Rationale:** A training session cannot have zero or negative elapsed time.
  Such records break speed calculations and distort weekly totals.
- **Example:** A `natation` session with `duration_min = 0` is flagged under
  `R04`.

---

## R05 — Negative distance (`negative_distance`)

- **Condition:** `distance_km < 0`.
- **Rationale:** Distance covered cannot be negative; this indicates a data
  entry or CSV corruption error.
- **Example:** A `course` session with `distance_km = -3.5` is flagged under
  `R05`.

---

## R06 — Excessive distance for activity (`max_distance_exceeded`)

- **Condition:** `distance_km` exceeds the single-session ceiling for that
  specific activity:
  - `course`: `> 100.0 km`
  - `vélo`: `> 300.0 km`
  - `natation`: `> 20.0 km`
- **Rationale:** Single-session distances above these limits strongly suggest a
  typo (e.g., extra digit) or a multi-day total logged as one session.
- **Example:** A `natation` session with `distance_km = 25.0` is flagged under
  `R06`.
