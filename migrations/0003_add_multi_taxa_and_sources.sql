ALTER TABLE sightings_alerts ADD COLUMN taxon_group TEXT NOT NULL DEFAULT 'birds';
ALTER TABLE sightings_alerts ADD COLUMN data_source TEXT NOT NULL DEFAULT 'ebird';
ALTER TABLE sightings_alerts ADD COLUMN is_threatened INTEGER NOT NULL DEFAULT 0;
ALTER TABLE sightings_alerts ADD COLUMN photo_url TEXT;
ALTER TABLE sightings_alerts ADD COLUMN photo_attribution TEXT;
ALTER TABLE sightings_alerts ADD COLUMN external_url TEXT;

CREATE INDEX IF NOT EXISTS idx_sightings_alerts_taxon_prob
    ON sightings_alerts (is_active, taxon_group, refind_probability DESC);
