"""SQLite database management with aiosqlite."""

import aiosqlite
import os

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS remotes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    host TEXT NOT NULL,
    user TEXT NOT NULL DEFAULT '',
    password TEXT DEFAULT '',
    projects_dir TEXT DEFAULT '~/projects',
    sandboxes_dir TEXT DEFAULT NULL,
    is_local INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sandboxes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    remote_id INTEGER NOT NULL REFERENCES remotes(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    ssh_port INTEGER DEFAULT 2222,
    container_user TEXT DEFAULT 'root',
    status TEXT DEFAULT 'unknown',
    last_seen TIMESTAMP,
    UNIQUE(remote_id, name)
);

CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sandbox_id INTEGER NOT NULL REFERENCES sandboxes(id) ON DELETE CASCADE,
    workspace_dir TEXT DEFAULT '/workspace',
    connected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    disconnected_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    dockerfile_override TEXT,
    compose_override TEXT,
    env_vars TEXT DEFAULT '{}',
    container_user TEXT DEFAULT 'root',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sandbox_env_vars (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sandbox_id INTEGER NOT NULL REFERENCES sandboxes(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    is_secret INTEGER DEFAULT 0,
    UNIQUE(sandbox_id, key)
);

CREATE TABLE IF NOT EXISTS activity_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    action TEXT NOT NULL,
    entity_type TEXT,
    entity_id INTEGER,
    entity_name TEXT,
    detail TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS remote_hosts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    remote_id INTEGER NOT NULL REFERENCES remotes(id) ON DELETE CASCADE,
    host TEXT NOT NULL,
    user TEXT NOT NULL DEFAULT '',
    password TEXT DEFAULT '',
    label TEXT DEFAULT '',
    is_reachable INTEGER DEFAULT 0,
    last_checked TIMESTAMP,
    priority INTEGER DEFAULT 0,
    UNIQUE(remote_id, host, user)
);
"""


async def get_db() -> aiosqlite.Connection:
    os.makedirs(os.path.dirname(settings.db_path), exist_ok=True)
    db = await aiosqlite.connect(settings.db_path)
    db.row_factory = aiosqlite.Row
    await db.execute("PRAGMA foreign_keys = ON")
    return db


async def init_db():
    db = await get_db()
    try:
        await db.executescript(SCHEMA)
        # Migration: add container_user column if missing (existing DBs)
        cursor = await db.execute("PRAGMA table_info(sandboxes)")
        columns = [row[1] for row in await cursor.fetchall()]
        if "container_user" not in columns:
            await db.execute(
                "ALTER TABLE sandboxes ADD COLUMN container_user TEXT DEFAULT 'root'"
            )
        # Migration: fix legacy default 'sandbox' → 'root'
        await db.execute(
            "UPDATE sandboxes SET container_user = 'root' WHERE container_user = 'sandbox'"
        )
        # Migration: add sandboxes_dir column if missing
        cursor = await db.execute("PRAGMA table_info(remotes)")
        remote_columns = [row[1] for row in await cursor.fetchall()]
        if "sandboxes_dir" not in remote_columns:
            await db.execute(
                "ALTER TABLE remotes ADD COLUMN sandboxes_dir TEXT DEFAULT NULL"
            )
        # Migration: seed existing remotes into remote_hosts
        cursor = await db.execute(
            "SELECT id, host, user, password FROM remotes WHERE is_local = 0 AND host != ''"
        )
        remotes_rows = await cursor.fetchall()
        for r in remotes_rows:
            await db.execute(
                "INSERT OR IGNORE INTO remote_hosts (remote_id, host, user, password, priority) VALUES (?, ?, ?, ?, 0)",
                (r[0], r[1], r[2], r[3]),
            )
        await db.commit()
    finally:
        await db.close()
