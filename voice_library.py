"""Account-scoped audio analyses. Raw recordings are never stored here."""

import os
import sqlite3
import time
import uuid
from contextlib import closing

DB_PATH = os.environ.get("GYERT_DB_PATH", "gyert_memory.db")


def _connect():
    db = sqlite3.connect(DB_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS voice_analyses (
        id TEXT PRIMARY KEY, owner TEXT NOT NULL, transcript TEXT NOT NULL,
        summary TEXT NOT NULL, created_at INTEGER NOT NULL
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS voice_analyses_owner_date ON voice_analyses(owner, created_at)")
    return db


def save(owner, transcript, summary):
    key = uuid.uuid4().hex
    with closing(_connect()) as db, db:
        db.execute("INSERT INTO voice_analyses VALUES (?, ?, ?, ?, ?)",
                   (key, owner, transcript, summary, int(time.time())))
    return key


def list_recent(owner):
    with closing(_connect()) as db:
        return [dict(row) for row in db.execute(
            "SELECT id, transcript, summary, created_at FROM voice_analyses "
            "WHERE owner = ? ORDER BY created_at DESC, rowid DESC LIMIT 20", (owner,))]


def delete(owner, key):
    with closing(_connect()) as db, db:
        return db.execute("DELETE FROM voice_analyses WHERE owner = ? AND id = ?", (owner, key)).rowcount > 0
