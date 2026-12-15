CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    login TEXT UNIQUE,
    password TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
    hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users ON DELETE CASCADE,
    expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS plans (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users ON DELETE CASCADE,
    title TEXT NOT NULL,
    deadline TEXT NOT NULL,
    daily_minutes INTEGER NOT NULL CHECK (daily_minutes BETWEEN 15 AND 480),
    color TEXT NOT NULL,
    sample INTEGER NOT NULL DEFAULT 0,
    source TEXT,
    summary TEXT NOT NULL DEFAULT '',
    changed INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS plan_owner ON plans(user_id);
CREATE TABLE IF NOT EXISTS subjects (
    id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL REFERENCES plans ON DELETE CASCADE,
    name TEXT NOT NULL,
    UNIQUE (plan_id, name)
);
CREATE TABLE IF NOT EXISTS materials (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users ON DELETE CASCADE,
    subject_id TEXT REFERENCES subjects ON DELETE SET NULL,
    name TEXT NOT NULL,
    size INTEGER NOT NULL,
    digest TEXT NOT NULL,
    format TEXT NOT NULL,
    body TEXT NOT NULL,
    status TEXT NOT NULL,
    note TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    manual INTEGER NOT NULL DEFAULT 0,
    sample INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    UNIQUE (user_id, digest)
);
CREATE INDEX IF NOT EXISTS material_subject ON materials(subject_id);
CREATE TABLE IF NOT EXISTS originals (
    material_id TEXT PRIMARY KEY REFERENCES materials ON DELETE CASCADE,
    content BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL REFERENCES plans ON DELETE CASCADE,
    subject_id TEXT REFERENCES subjects ON DELETE SET NULL,
    material_id TEXT REFERENCES materials ON DELETE SET NULL,
    day TEXT NOT NULL,
    title TEXT NOT NULL,
    detail TEXT NOT NULL,
    minutes INTEGER NOT NULL CHECK (minutes > 0),
    done INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS task_plan ON tasks(plan_id, day);
CREATE TABLE IF NOT EXISTS drafts (
    id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL UNIQUE REFERENCES plans ON DELETE CASCADE,
    fingerprint TEXT NOT NULL,
    payload TEXT NOT NULL
);
-- Some older accounts opted into keeping a guest demo. Preserve those rows while
-- excluding them from every personal workspace, even for a still-valid session.
CREATE VIEW IF NOT EXISTS workspace_plans AS
    SELECT p.rowid AS seq, p.* FROM plans p JOIN users u ON u.id=p.user_id
    WHERE p.sample=0 OR u.password IS NULL;
CREATE VIEW IF NOT EXISTS workspace_materials AS
    SELECT m.rowid AS seq, m.* FROM materials m JOIN users u ON u.id=m.user_id
    WHERE m.sample=0 OR u.password IS NULL;
CREATE VIEW IF NOT EXISTS workspace_tasks AS
    SELECT t.rowid AS seq, p.user_id, t.* FROM tasks t JOIN workspace_plans p ON p.id=t.plan_id
    WHERE t.material_id IS NULL OR EXISTS (
        SELECT 1 FROM workspace_materials m WHERE m.id=t.material_id AND m.user_id=p.user_id
    );
-- Do not retain an old association after a file is moved between subjects.
CREATE TRIGGER IF NOT EXISTS material_moved
AFTER UPDATE OF subject_id ON materials
WHEN OLD.subject_id IS NOT NEW.subject_id
BEGIN
    UPDATE tasks SET material_id=NULL WHERE material_id=NEW.id;
    UPDATE plans SET changed=1 WHERE source IS NOT NULL AND id IN
        (SELECT plan_id FROM subjects WHERE id IN (OLD.subject_id, NEW.subject_id));
END;
CREATE TRIGGER IF NOT EXISTS material_removed
BEFORE DELETE ON materials
BEGIN
    UPDATE plans SET changed=1 WHERE source IS NOT NULL AND id IN
        (SELECT plan_id FROM subjects WHERE id=OLD.subject_id);
END;
