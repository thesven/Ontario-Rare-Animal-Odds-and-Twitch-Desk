-- Keys are stored only as a SHA-256 hash. The key itself is shown once, when it is made.
CREATE TABLE api_keys (
    id INTEGER PRIMARY KEY,
    key_hash TEXT NOT NULL UNIQUE,
    label TEXT NOT NULL,
    terms_version TEXT NOT NULL,
    created_at TEXT NOT NULL,
    revoked_at TEXT
);

-- One row per key per UTC day, so counting a request costs a single row write.
CREATE TABLE daily_usage (
    day TEXT NOT NULL,
    key_id INTEGER NOT NULL,
    requests INTEGER NOT NULL,
    PRIMARY KEY (day, key_id)
) WITHOUT ROWID;

-- Holds the switch that turns the whole server off without a deploy.
CREATE TABLE settings (
    name TEXT PRIMARY KEY,
    value TEXT NOT NULL
) WITHOUT ROWID;

INSERT INTO settings (name, value) VALUES ('server', 'on');
