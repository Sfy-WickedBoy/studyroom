CREATE TABLE IF NOT EXISTS study_limits (
    user_id TEXT PRIMARY KEY REFERENCES users ON DELETE CASCADE,
    daily_minutes INTEGER NOT NULL CHECK (daily_minutes BETWEEN 15 AND 480)
);

-- A workspace preview must not displace any single-plan draft.
CREATE TABLE IF NOT EXISTS balance_drafts (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL UNIQUE REFERENCES users ON DELETE CASCADE,
    fingerprint TEXT NOT NULL,
    payload TEXT NOT NULL
);
