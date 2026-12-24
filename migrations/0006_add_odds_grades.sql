-- One row per active alert per Ontario morning: the odds shown, and the first report after them.
-- These rows are the evidence for grading the odds, so nothing prunes them. There is no foreign
-- key to sightings_alerts on purpose: those rows are deleted after the retention window.
CREATE TABLE IF NOT EXISTS odds_grades (
    alert_id TEXT NOT NULL,
    line_date TEXT NOT NULL,
    line_at TEXT NOT NULL,
    refind_probability REAL NOT NULL,
    scoring_version INTEGER NOT NULL,
    scoring_factors_json TEXT NOT NULL,
    species_code TEXT NOT NULL,
    common_name TEXT NOT NULL,
    scientific_name TEXT NOT NULL,
    taxon_group TEXT NOT NULL,
    data_source TEXT NOT NULL,
    rarity_tier TEXT NOT NULL,
    ontario_region TEXT NOT NULL,
    is_private_location INTEGER NOT NULL,
    confirmation_count INTEGER NOT NULL,
    observer_count INTEGER NOT NULL,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    next_seen_at TEXT,
    PRIMARY KEY (alert_id, line_date)
);

-- Serves the once-a-morning check for existing rows and grading over a range of days.
CREATE INDEX IF NOT EXISTS idx_odds_grades_line_date ON odds_grades (line_date);
