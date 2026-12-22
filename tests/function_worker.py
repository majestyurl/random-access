"""Loopback only. Exercise the Vercel handler against a SQLite substitute."""
import os
import sqlite3
import sys
from pathlib import Path
from types import ModuleType
from http.server import ThreadingHTTPServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class StandIn:
    closed = False

    def __init__(self, url, **options):
        assert url == "stand-in" and options["sslmode"] == "require"
        self.db = sqlite3.connect(Path(os.environ["RA_DATA"]) / "test.db", timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("BEGIN IMMEDIATE")

    def execute(self, sql, params):
        if sql.startswith("SELECT pg_advisory_xact_lock"):
            return
        sql = sql.replace("BIGSERIAL PRIMARY KEY", "INTEGER PRIMARY KEY AUTOINCREMENT")
        return self.db.execute(sql.removesuffix(" FOR UPDATE").replace("%s", "?"), params)

    def commit(self):
        self.db.commit()

    def rollback(self):
        self.db.rollback()

    def close(self):
        self.db.close()
        self.closed = True


driver = sys.modules["psycopg"] = ModuleType("psycopg")
driver.connect = StandIn
rows = sys.modules["psycopg.rows"] = ModuleType("rows")
rows.dict_row = object()
os.environ["DATABASE_URL"] = "stand-in"
from api.shelf import handler

ThreadingHTTPServer(("127.0.0.1", int(os.environ["RA_PORT"])), handler).serve_forever()
