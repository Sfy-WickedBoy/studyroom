-- Offsets address the cleaned materials.body in Unicode code points, [start, end).
-- Pre-existing materials have no inferred page numbers.
CREATE TABLE IF NOT EXISTS material_locations (
    material_id TEXT NOT NULL REFERENCES materials(id) ON DELETE CASCADE,
    start INTEGER NOT NULL CHECK (start >= 0),
    end INTEGER NOT NULL CHECK (end > start),
    label TEXT NOT NULL,
    page INTEGER CHECK (page > 0),
    PRIMARY KEY (material_id, start)
) WITHOUT ROWID;

-- SQLite stores the rowid after user_id in this index. A reclassification pass
-- can read the owner's materials in import order without sorting whole bodies.
CREATE INDEX IF NOT EXISTS material_owner_order ON materials(user_id);

CREATE TRIGGER IF NOT EXISTS invalidate_material_locations
AFTER UPDATE OF body ON materials
WHEN OLD.body IS NOT NEW.body
BEGIN
    DELETE FROM material_locations WHERE material_id=NEW.id;
END;
