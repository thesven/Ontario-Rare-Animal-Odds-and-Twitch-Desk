CREATE TABLE IF NOT EXISTS sightings_alerts (
    alert_id TEXT PRIMARY KEY,
    species_code TEXT NOT NULL,
    common_name TEXT NOT NULL,
    scientific_name TEXT NOT NULL,
    hotspot_id TEXT,
    hotspot_name TEXT NOT NULL,
    ontario_region TEXT NOT NULL,
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    last_seen_at TEXT NOT NULL,
    confirmation_count INTEGER NOT NULL DEFAULT 1,
    refind_probability REAL NOT NULL,
    trend_direction TEXT NOT NULL DEFAULT 'steady',
    last_checked_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS probability_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_id TEXT NOT NULL REFERENCES sightings_alerts(alert_id),
    recorded_at TEXT NOT NULL,
    refind_probability REAL NOT NULL,
    confirmation_count INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_briefings (
    alert_id TEXT PRIMARY KEY REFERENCES sightings_alerts(alert_id),
    headline TEXT NOT NULL,
    odds_rationale TEXT NOT NULL,
    weather_and_habitat_notes TEXT NOT NULL,
    field_considerations TEXT NOT NULL,
    probability_at_generation REAL NOT NULL,
    model_name TEXT NOT NULL,
    generated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sightings_alerts_region_prob
    ON sightings_alerts (ontario_region, refind_probability DESC);

CREATE INDEX IF NOT EXISTS idx_probability_snapshots_alert_time
    ON probability_snapshots (alert_id, recorded_at DESC);
