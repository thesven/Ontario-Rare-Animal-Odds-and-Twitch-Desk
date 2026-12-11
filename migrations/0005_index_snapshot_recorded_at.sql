-- Serves the per-run retention prune (DELETE ... WHERE recorded_at < ?), which otherwise
-- scans every probability_snapshots row on each pipeline run and counts each one against
-- the Workers Free daily D1 rows-read limit. Costs one extra index row per snapshot write.
CREATE INDEX IF NOT EXISTS idx_probability_snapshots_recorded_at
    ON probability_snapshots (recorded_at);
