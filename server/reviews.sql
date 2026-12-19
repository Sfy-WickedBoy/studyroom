-- A card outlives its tasks, subject and source. All instants are ISO 8601 in UTC.
CREATE TABLE IF NOT EXISTS review_cards (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users ON DELETE CASCADE,
    subject_id TEXT REFERENCES subjects ON DELETE SET NULL,
    material_id TEXT REFERENCES materials ON DELETE SET NULL,
    sample INTEGER NOT NULL CHECK (sample IN (0, 1)),
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    reason TEXT NOT NULL,
    quote TEXT NOT NULL,
    quote_offset INTEGER,
    state TEXT NOT NULL,
    due_at TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    create_request TEXT,
    UNIQUE (user_id, create_request)
);
CREATE INDEX IF NOT EXISTS review_due ON review_cards(user_id, due_at, id);
CREATE INDEX IF NOT EXISTS review_subject ON review_cards(subject_id);
CREATE INDEX IF NOT EXISTS review_source ON review_cards(material_id);

CREATE TABLE IF NOT EXISTS review_events (
    card_id TEXT NOT NULL REFERENCES review_cards ON DELETE CASCADE,
    request_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    reviewed_at TEXT NOT NULL,
    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 4),
    response TEXT NOT NULL,
    reason TEXT NOT NULL,
    due_at TEXT NOT NULL,
    scheduler TEXT NOT NULL,
    PRIMARY KEY (card_id, request_id),
    UNIQUE (card_id, version)
);

CREATE VIEW IF NOT EXISTS workspace_reviews AS
    SELECT c.*, p.id AS plan_id, p.deadline
    FROM review_cards c JOIN users u ON u.id=c.user_id
    LEFT JOIN subjects s ON s.id=c.subject_id
    LEFT JOIN workspace_plans p ON p.id=s.plan_id AND p.user_id=c.user_id
    WHERE (c.sample=0 OR u.password IS NULL)
      AND (c.subject_id IS NULL OR p.id IS NOT NULL)
      AND (c.material_id IS NULL OR EXISTS (
          SELECT 1 FROM workspace_materials m WHERE m.id=c.material_id AND m.user_id=c.user_id
      ));

-- A new classification must not silently change the subject of an existing card.
CREATE TRIGGER IF NOT EXISTS review_source_moved
AFTER UPDATE OF subject_id ON materials
WHEN OLD.subject_id IS NOT NEW.subject_id
BEGIN
    UPDATE review_cards SET material_id=NULL WHERE material_id=NEW.id
        AND (OLD.subject_id IS NOT NULL OR subject_id IS NOT NEW.subject_id);
END;

-- Covers foreign key SET NULL and reclassification. Explicit edits increment version themselves.
CREATE TRIGGER IF NOT EXISTS review_detached
AFTER UPDATE OF subject_id, material_id ON review_cards
WHEN OLD.version=NEW.version AND
     (OLD.subject_id IS NOT NEW.subject_id OR OLD.material_id IS NOT NEW.material_id)
BEGIN
    DELETE FROM review_cards WHERE id=OLD.id AND sample=1;
    UPDATE review_cards SET version=version+1,
        quote=CASE WHEN material_id IS NULL THEN '' ELSE quote END,
        quote_offset=CASE WHEN material_id IS NULL THEN NULL ELSE quote_offset END
        WHERE id=OLD.id;
END;

CREATE TRIGGER IF NOT EXISTS review_demo_converted
BEFORE UPDATE OF sample ON plans
WHEN OLD.sample=1 AND NEW.sample=0
BEGIN
    DELETE FROM review_cards WHERE sample=1 AND subject_id IN
        (SELECT id FROM subjects WHERE plan_id=OLD.id);
END;
