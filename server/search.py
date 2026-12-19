"""A literal substring search with an optional SQLite trigram candidate index."""

import sqlite3

_TRIGGERS = {
    "material_fts_insert": """
        AFTER INSERT ON materials BEGIN
          INSERT INTO material_fts(rowid,body) VALUES (new.rowid,new.body);
        END""",
    "material_fts_delete": """
        AFTER DELETE ON materials BEGIN
          INSERT INTO material_fts(material_fts,rowid,body) VALUES ('delete',old.rowid,old.body);
        END""",
    "material_fts_update": """
        AFTER UPDATE OF body ON materials BEGIN
          INSERT INTO material_fts(material_fts,rowid,body) VALUES ('delete',old.rowid,old.body);
          INSERT INTO material_fts(rowid,body) VALUES (new.rowid,new.body);
        END""",
}


def initialize_search(db: sqlite3.Connection) -> None:
    """Build once for older libraries. Some distributions omit FTS5 or trigram."""
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("CREATE VIRTUAL TABLE temp.fts_probe USING fts5(body,tokenize='trigram')")
        db.execute("DROP TABLE temp.fts_probe")
    except sqlite3.OperationalError as exc:
        if not any(s in str(exc).lower() for s in ("no such module", "no such tokenizer")):
            raise
        # A database moved from a newer SQLite must remain writable here.
        # Removing these triggers forces a rebuild on the next capable runtime.
        for name in _TRIGGERS:
            db.execute(f"DROP TRIGGER IF EXISTS {name}")
        db.commit()
        return
    existing = {
        r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE name GLOB 'material_fts*'")
    }
    if "material_fts" not in existing or not _TRIGGERS.keys() <= existing:
        db.execute(
            """CREATE VIRTUAL TABLE IF NOT EXISTS material_fts
               USING fts5(body, content='materials', content_rowid='rowid', tokenize='trigram')"""
        )
        db.execute("INSERT INTO material_fts(material_fts) VALUES('rebuild')")
        for name, action in _TRIGGERS.items():
            db.execute(f"CREATE TRIGGER IF NOT EXISTS {name} {action}")
    db.commit()


def search_materials(db: sqlite3.Connection, user_id: str, term: str) -> dict[str, str]:
    """Only return verified literal matches from this user's visible materials."""
    key = term.strip()
    if not key or "\x00" in key:
        return {}
    args = [key, user_id]
    sql = """SELECT id, substr(body,max(1,instr(lower(body),lower(?1))-26),length(?1)+80) AS excerpt
             FROM workspace_materials WHERE user_id=?2 AND instr(lower(body),lower(?1))>0"""
    # A trigram MATCH never finds a one- or two-character query such as “积分”.
    if (
        len(key) >= 3
        and db.execute(
            "SELECT 1 FROM sqlite_schema WHERE type='trigger' AND name='material_fts_insert'"
        ).fetchone()
    ):
        sql += " AND seq IN (SELECT rowid FROM material_fts WHERE material_fts MATCH ?)"
        args.append('"' + key.replace('"', '""') + '"')
    return {
        row["id"]: " ".join(row["excerpt"].split())
        for row in db.execute(sql + " ORDER BY seq DESC", args)
    }
