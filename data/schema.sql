CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    athlete TEXT NOT NULL,
    date TEXT NOT NULL,
    activity TEXT NOT NULL,
    duration_min REAL NOT NULL,
    distance_km REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_date_athlete
    ON sessions (date, athlete);
