-- Columns needed to rebuild and rank carried-forward iNaturalist alerts from D1.
ALTER TABLE sightings_alerts ADD COLUMN is_reviewed_valid INTEGER NOT NULL DEFAULT 0;
ALTER TABLE sightings_alerts ADD COLUMN global_obs_count INTEGER;

-- No query orders sightings_alerts by refind_probability (visitors read the KV snapshot),
-- and every probability change rewrote all three index rows, so drop them to save D1
-- rows written on the Workers Free daily budget.
DROP INDEX IF EXISTS idx_sightings_alerts_region_prob;
DROP INDEX IF EXISTS idx_sightings_alerts_active_prob;
DROP INDEX IF EXISTS idx_sightings_alerts_taxon_prob;

-- Serves stale deactivation, the bounded previous-state load, and inactive-row pruning.
CREATE INDEX IF NOT EXISTS idx_sightings_alerts_active_last_seen
    ON sightings_alerts (is_active, last_seen_at);
