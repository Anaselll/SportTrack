CREATE TABLE IF NOT EXISTS sessions (
    id INT AUTO_INCREMENT PRIMARY KEY,
    athlete VARCHAR(100) NOT NULL,
    date VARCHAR(10) NOT NULL,
    activity VARCHAR(50) NOT NULL,
    duration_min DOUBLE NOT NULL,
    distance_km DOUBLE NOT NULL,
    INDEX idx_sessions_date_athlete (date, athlete)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
