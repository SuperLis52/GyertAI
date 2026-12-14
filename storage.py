"""Use local SQLite or a private PostgreSQL schema on the hosted service."""
import os
import sqlite3
import threading

from dotenv import load_dotenv

load_dotenv(encoding="utf-8-sig")

DB_PATH = os.environ.get("GYERT_DB_PATH", "gyert_memory.db")
DATABASE_URL = os.environ.get("GYERT_DATABASE_URL")
POSTGRES = bool(DATABASE_URL)


class PostgresConnection:
    def __init__(self, rows, autocommit):
        import psycopg
        from psycopg.rows import dict_row, tuple_row

        self.driver = psycopg
        self.rows = dict_row if rows else tuple_row
        self.autocommit = autocommit
        self.lock = threading.Lock()
        self.db = self._open()

    def _open(self):
        db = self.driver.connect(DATABASE_URL, connect_timeout=10,
                                 autocommit=True, row_factory=self.rows)
        try:
            db.execute("CREATE SCHEMA IF NOT EXISTS gyertai_private")
            db.execute("SET search_path TO gyertai_private, pg_catalog")
            db.autocommit = self.autocommit
            return db
        except Exception:
            db.close()
            raise

    def execute(self, query, args=()):
        with self.lock:
            if self.db.closed:
                self.db = self._open()
            return self.db.execute(query.replace("?", "%s"), args)

    def executescript(self, script):
        self.db.execute(script)

    def commit(self):
        self.db.commit()

    def close(self):
        self.db.close()

    def __enter__(self):
        self.transaction = self.db.transaction()
        self.transaction.__enter__()
        return self

    def __exit__(self, *exc):
        return self.transaction.__exit__(*exc)


def connect(*, rows=True, autocommit=False, shared=False):
    if POSTGRES:
        return PostgresConnection(rows, autocommit)
    db = sqlite3.connect(DB_PATH, timeout=10, check_same_thread=not shared)
    if rows:
        db.row_factory = sqlite3.Row
    return db
