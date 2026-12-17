"""Safe, idempotent upgrades for the database and for saved game states.

Rules:
- Nothing is ever dropped or deleted. Tables and columns are only added.
- A dated backup copy of an existing database is made before its first upgrade.
- Running any migration twice changes nothing the second time.
"""
import shutil
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

DB_SCHEMA_VERSION = 2
STATE_SCHEMA_VERSION = 3
LEGACY_RUN = "legacy"  # memories saved before playthroughs had their own scope


# --------------------------------------------------------------------------- database
def _db_version(con):
    con.execute("CREATE TABLE IF NOT EXISTS schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    row = con.execute("SELECT value FROM schema_meta WHERE key='db_version'").fetchone()
    return int(row[0]) if row else 1


def backup_db(db_path, label="pre-v2"):
    """Copy the database to <db folder>/backups/<name>.<date-time>.<label>.db and return the path."""
    db_path = Path(db_path)
    folder = db_path.parent / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    target = folder / f"{db_path.stem}.{stamp}.{label}.db"
    n = 1
    while target.exists():
        target = folder / f"{db_path.stem}.{stamp}-{n}.{label}.db"
        n += 1
    src = sqlite3.connect(db_path)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)  # consistent copy even if the file is in use
    finally:
        dst.close()
        src.close()
    return target


def migrate_db(db_path):
    """Upgrade the database in place. Returns the backup path if one was made, else None."""
    db_path = Path(db_path)
    existed = db_path.exists() and db_path.stat().st_size > 0
    backup = None
    if existed:
        con = sqlite3.connect(db_path)
        try:
            has_tables = con.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0] > 0
            meta = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_meta'").fetchone()
            version = 1
            if meta:
                row = con.execute("SELECT value FROM schema_meta WHERE key='db_version'").fetchone()
                version = int(row[0]) if row else 1
        finally:
            con.close()
        if has_tables and version < DB_SCHEMA_VERSION:
            backup = backup_db(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    try:
        version = _db_version(con)
        if version < 2:
            # Playthrough scope lives in a link table: player_memories keeps its rows and its
            # UNIQUE rule untouched, and one remembered fact can belong to several playthroughs.
            con.execute("""CREATE TABLE IF NOT EXISTS memory_runs (
                memory_id TEXT NOT NULL, run_id TEXT NOT NULL, forgotten INTEGER NOT NULL DEFAULT 0,
                linked_at TEXT NOT NULL, PRIMARY KEY(memory_id, run_id))""")
            con.execute("CREATE INDEX IF NOT EXISTS idx_memory_runs_run ON memory_runs(run_id)")
            con.execute("INSERT OR REPLACE INTO schema_meta(key, value) VALUES('db_version', ?)", (str(DB_SCHEMA_VERSION),))
        con.commit()
    finally:
        con.close()
    return backup


# --------------------------------------------------------------------------- saved game state
def migrate_state(state):
    """Bring a saved game up to the current schema. Safe to call on every load.

    Version 1 saves get: a playthrough id (their existing memories are the 'legacy' scope),
    an emotion state, and an event memory rebuilt from what Mira already knew.
    Version 2 saves get: their last line's expression renamed to the new art's ids (the old
    sprite-sheet paths are replaced by the new image). Nothing else in the save changes.
    """
    from . import emotion, events  # local import: these modules import nothing from here

    if not isinstance(state, dict):
        return state
    if state.get("schema", 1) >= STATE_SCHEMA_VERSION and "events" in state and "emotion" in state:
        return state
    _migrate_art(state)
    state.setdefault("run_id", LEGACY_RUN if state.get("schema", 1) < 2 else uuid.uuid4().hex)
    state.setdefault("flags", {})
    state["flags"].setdefault("dodges", {})
    if "emotion" not in state:
        state["emotion"] = emotion.initial(state.get("rel") or {})
    if "events" not in state:
        state["events"] = []
        events.backfill_from_knowledge(state)
    state["schema"] = STATE_SCHEMA_VERSION
    return state


def _migrate_art(state):
    """v3: the new art has its own expression ids. Map the saved line's face; keep everything else."""
    from . import sprites  # local import: sprites reads the art manifest
    line = state.get("last_line")
    if isinstance(line, dict):
        face = sprites.normalize(line.get("expression")) or "neutral"
        img = sprites.expression_image(face)
        line["expression"] = face
        line["mood"] = sprites.mood_of(face)
        line["portrait"] = img["url"] if img else None
        line.setdefault("scene", None)
