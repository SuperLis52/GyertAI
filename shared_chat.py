"""Private conversation and attachments shared by the signed-in clients."""

import os
import sqlite3
import uuid
from contextlib import contextmanager

DB_PATH = os.environ.get("GYERT_DB_PATH", "gyert_memory.db")
MAX_TURNS = 40
MAX_MEDIA_BYTES = 40 * 1024 * 1024


@contextmanager
def _database():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS shared_turns (
            seq INTEGER PRIMARY KEY, owner TEXT NOT NULL, user_text TEXT NOT NULL,
            reply TEXT NOT NULL, media_id TEXT UNIQUE, media_name TEXT,
            media_type TEXT, media BLOB
        )""")
        conn.execute("CREATE INDEX IF NOT EXISTS shared_by_owner ON shared_turns(owner, seq)")
        with conn:
            yield conn
    finally:
        conn.close()


def store(owner, user_text, reply, attachment=None):
    media_id = uuid.uuid4().hex if attachment else None
    filename, content_type, content = attachment or (None, None, None)
    with _database() as conn:
        conn.execute(
            "INSERT INTO shared_turns(owner,user_text,reply,media_id,media_name,media_type,media) "
            "VALUES (?,?,?,?,?,?,?)", (owner, user_text, reply, media_id, filename, content_type, content),
        )
        conn.execute(
            "DELETE FROM shared_turns WHERE owner=? AND seq NOT IN "
            "(SELECT seq FROM shared_turns WHERE owner=? ORDER BY seq DESC LIMIT ?)",
            (owner, owner, MAX_TURNS),
        )
        used = 0
        for row in conn.execute(
            "SELECT seq,length(media) AS size FROM shared_turns WHERE owner=? AND media IS NOT NULL ORDER BY seq DESC",
            (owner,),
        ).fetchall():
            used += row["size"]
            if used > MAX_MEDIA_BYTES:
                conn.execute("UPDATE shared_turns SET media=NULL WHERE owner=? AND seq=?", (owner, row["seq"]))


def history(owner, limit=MAX_TURNS):
    with _database() as conn:
        rows = conn.execute(
            "SELECT seq,user_text,reply,CASE WHEN media IS NOT NULL THEN media_id END AS media_id,"
            "media_name,media_type FROM shared_turns WHERE owner=? ORDER BY seq DESC LIMIT ?", (owner, limit),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


def model_context(owner):
    with _database() as conn:
        rows = conn.execute(
            "SELECT user_text,reply,CASE WHEN media_type='text/plain' "
            "THEN substr(CAST(media AS TEXT),1,4000) END AS text_file "
            "FROM shared_turns WHERE owner=? ORDER BY seq DESC LIMIT 8", (owner,),
        ).fetchall()
    context = []
    for row in reversed(rows):
        user_text = row["user_text"][:5000]
        if row["text_file"]:
            user_text += "\nПриложенный текст:\n" + row["text_file"]
        context.extend((
            {"role": "user", "content": user_text},
            {"role": "assistant", "content": row["reply"][:5000]},
        ))
    return context


def attachment(owner, media_id):
    with _database() as conn:
        row = conn.execute(
            "SELECT media_name,media_type,media FROM shared_turns WHERE owner=? AND media_id=? AND media IS NOT NULL",
            (owner, media_id),
        ).fetchone()
    return (row["media_name"], row["media_type"], row["media"]) if row else None
