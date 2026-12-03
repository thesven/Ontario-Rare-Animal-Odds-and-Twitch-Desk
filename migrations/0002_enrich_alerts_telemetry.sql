ALTER TABLE sightings_alerts ADD COLUMN county_name TEXT NOT NULL DEFAULT '';
ALTER TABLE sightings_alerts ADD COLUMN first_seen_at TEXT NOT NULL DEFAULT '';
ALTER TABLE sightings_alerts ADD COLUMN observer_count INTEGER NOT NULL DEFAULT 1;
ALTER TABLE sightings_alerts ADD COLUMN is_private_location INTEGER NOT NULL DEFAULT 0;
ALTER TABLE sightings_alerts ADD COLUMN rarity_tier TEXT NOT NULL DEFAULT 'notable';
ALTER TABLE sightings_alerts ADD COLUMN scoring_factors_json TEXT NOT NULL DEFAULT '[]';
ALTER TABLE sightings_alerts ADD COLUMN weather_json TEXT;
ALTER TABLE sightings_alerts ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1;

ALTER TABLE ai_briefings ADD COLUMN is_fallback INTEGER NOT NULL DEFAULT 0;

CREATE INDEX IF NOT EXISTS idx_sightings_alerts_active_prob
    ON sightings_alerts (is_active, refind_probability DESC);
