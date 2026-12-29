# Normal Baseline Generator Rules

This document describes the assumptions used by `scripts/build_normal_baseline.py` to generate `data/normal_baseline.csv` for unsupervised `IsolationForest` training.

## Weekly Volume (WHO 2020 Guidance)

Weekly training volume follows the **WHO 2020 Guidelines on Physical Activity and Sedentary Behaviour** for adults:
- **150 to 300 minutes** of moderate-intensity aerobic physical activity per week, **or**
- **75 to 150 minutes** of vigorous-intensity aerobic physical activity per week (or an equivalent combination).

> **Important:** The WHO 2020 guidelines specify duration and intensity only. They do **not** define speed or distance values; the speed and distance ranges below are project-specific modeling assumptions.

## Per-Sport Assumptions

- **Athletes:** `Ali`, `Sara`, `Youssef`
- **Activities:** `course`, `vélo`, `natation`
- **Session duration:** `20` to `120` minutes
- **Speed ranges (km/h, assumed normal):**
  - `course`: `8.0` to `13.0` km/h
  - `vélo`: `18.0` to `35.0` km/h
  - `natation`: `1.5` to `3.5` km/h
- **Distance formula:** `distance_km = speed_kmh * duration_min / 60`
