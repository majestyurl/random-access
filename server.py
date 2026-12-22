#!/usr/bin/env python3
"""Shared Random Access shelf. SQLite locally, pooled Postgres on Vercel."""

import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("RA_DATA", ROOT / "data"))
DB_PATH = DATA / "folders.db"
TOKEN_FILE = DATA / "moderator-token"
HOST = os.environ.get("RA_HOST", "127.0.0.1")
PORT = int(os.environ.get("RA_PORT", "8799"))
MAX_BODY = 48_000
MAX_PICKS = 12
BLOCKED_HOSTS = {"blocked.example", "malware.test"}
REASONS = {"scam", "malware", "harassment", "illegal", "other"}
LOOKS = ["Moonlight", "Bubblegum", "Mandarin", "Stardust", "Mint"]
KINDS = {"Website", "Song", "Video", "Game", "Movie", "Book"}
WINDOW = 600
WRITE_LIMIT = 30

HOSTED = False
MODERATOR = None
ART = {}


def moderator_token():
    if os.environ.get("RA_MODERATOR_TOKEN"):
        return os.environ["RA_MODERATOR_TOKEN"]
    DATA.mkdir(parents=True, exist_ok=True)
    if TOKEN_FILE.exists():
        return TOKEN_FILE.read_text().strip()
    value = secrets.token_urlsafe(24)
    TOKEN_FILE.write_text(value + "\n")
    os.chmod(TOKEN_FILE, 0o600)
    return value


SCHEMA = """
        CREATE TABLE IF NOT EXISTS folders (
          id TEXT PRIMARY KEY,
          name TEXT NOT NULL,
          bio TEXT NOT NULL,
          look TEXT NOT NULL,
          job TEXT NOT NULL,
          picture TEXT NOT NULL,
          ink TEXT NOT NULL,
          tint TEXT NOT NULL,
          caption TEXT NOT NULL,
          picks TEXT NOT NULL,
          key_hash TEXT,
          seeded INTEGER NOT NULL DEFAULT 0,
          hidden INTEGER NOT NULL DEFAULT 0,
          created DOUBLE PRECISION NOT NULL
        );
        CREATE TABLE IF NOT EXISTS reports (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          folder_id TEXT NOT NULL,
          pick_index INTEGER,
          reason TEXT NOT NULL,
          created DOUBLE PRECISION NOT NULL,
          open INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS suppressed (
          folder_id TEXT NOT NULL,
          digest TEXT NOT NULL,
          PRIMARY KEY(folder_id, digest)
        );
        CREATE TABLE IF NOT EXISTS writes (
          client TEXT NOT NULL,
          stamp DOUBLE PRECISION NOT NULL
        );
        CREATE INDEX IF NOT EXISTS writes_stamp ON writes(stamp);
"""


class Postgres:
    def __init__(self):
        import psycopg
        from psycopg.rows import dict_row
        self.conn = psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row,
                                    connect_timeout=8, prepare_threshold=None, sslmode="require")

    def execute(self, sql, params=()):
        return self.conn.execute(sql.replace("?", "%s"), params)

    def commit(self):
        self.conn.commit()

    def close(self):
        if not self.conn.closed:
            try:
                self.conn.rollback()
            finally:
                self.conn.close()


def connect(write=False):
    if HOSTED:
        return Postgres()
    db = sqlite3.connect(DB_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    if write:
        db.execute("BEGIN IMMEDIATE")
    return db


def initialize(hosted=False):
    global HOSTED, MODERATOR
    HOSTED = hosted
    if not hosted and os.environ.get("VERCEL"):
        raise RuntimeError("Local mode unavailable on Vercel")
    MODERATOR = os.environ["RA_MODERATOR_TOKEN"] if hosted else moderator_token()
    if not hosted:
        DATA.mkdir(parents=True, exist_ok=True)
    db = connect(write=True)
    try:
        schema = SCHEMA
        if hosted:
            # Serialize schema creation and seeding across simultaneous cold starts.
            db.execute("SELECT pg_advisory_xact_lock(870012)")
            schema = schema.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
        for statement in schema.split(";"):
            if statement.strip():
                db.execute(statement)
        seed(db)
        load_art(db)
        db.commit()
    finally:
        db.close()


def locked(sql):
    return sql + " FOR UPDATE" if HOSTED else sql


def seed(db):
    count = db.execute("SELECT COUNT(*) AS n FROM folders").fetchone()["n"]
    if count:
        return
    people = json.loads((ROOT / "seed.json").read_text())
    now = time.time()
    for index, person in enumerate(people):
        ART[person["look"]] = person
        db.execute(
            """INSERT INTO folders
               (id,name,bio,look,job,picture,ink,tint,caption,picks,key_hash,seeded,hidden,created)
               VALUES (?,?,?,?,?,?,?,?,?,?,NULL,1,0,?)""",
            (
                f"seed-{index+1}",
                person["name"],
                person["bio"],
                person["look"],
                person["job"],
                person["picture"],
                person["ink"],
                person["tint"],
                person["caption"],
                json.dumps(person["picks"]),
                now + index,
            ),
        )


def load_art(db):
    if ART:
        return
    for row in db.execute("SELECT * FROM folders WHERE seeded=1 ORDER BY created"):
        ART[row["look"]] = {
            "picture": row["picture"],
            "ink": row["ink"],
            "tint": row["tint"],
            "job": row["job"],
        }


def key_hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def same_secret(left, right):
    if not isinstance(left, str) or not isinstance(right, str) or not left or not right:
        return False
    return secrets.compare_digest(left.encode(), right.encode())


def clean_text(value, limit, newlines=False):
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or len(value) > limit:
        return None
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", value):
        return None
    if not newlines and any(ch in value for ch in "\n\r"):
        return None
    return value


def web_link(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 4096:
        return None
    try:
        return parse_web_link(value)
    except (ValueError, UnicodeError):
        return None


def parse_web_link(value):
    if not re.match(r"^https?://[^/?#]+", value, re.I):
        return None
    if re.search(r"[\s\\\"<>\x00-\x1f\x7f]", value):
        return None
    parts = re.split(r"[/?#]", value, maxsplit=3)
    auth = parts[2] if len(parts) > 2 else ""
    if re.search(r"[@%]", auth) or re.search(r"%(?![a-fA-F\d]{2})", value):
        return None
    colon = auth.rfind(":")
    raw_port = "" if colon < 0 else auth[colon + 1 :]
    if colon >= 0 and not re.fullmatch(r"[1-9]\d{0,4}", raw_port):
        return None
    if raw_port and int(raw_port) > 65535:
        return None
    parsed = urlparse(value)
    host = (parsed.hostname or "").rstrip(".")
    implied = "443" if parsed.scheme == "https" else "80"
    port = parsed.port
    seen = str(port) if port else (implied if raw_port == implied else "")
    if seen != raw_port:
        return None
    if parsed.username or parsed.password or len(host) > 253 or "." not in host:
        return None
    labels = host.split(".")
    if not all(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label) for label in labels):
        return None
    lowered = host.lower()
    if lowered in BLOCKED_HOSTS or any(lowered == item or lowered.endswith("." + item) for item in BLOCKED_HOSTS):
        return None
    return parsed.geturl()


def folder_from(body, art_job=False, *, editing=False):
    if not isinstance(body, dict):
        return None, "That folder could not be read."
    name = clean_text(body.get("name"), 40)
    bio = clean_text(body.get("bio"), 240, newlines=True)
    look = body.get("look")
    picks = body.get("picks")
    if not name:
        return None, "Enter a name or handle."
    if not bio:
        return None, "Tell us why this folder matters to you."
    if look not in LOOKS or look not in ART:
        return None, "Choose one of the free folder looks."
    minimum = 1 if editing else 3
    if not isinstance(picks, list) or not minimum <= len(picks) <= MAX_PICKS:
        if editing:
            return None, "Keep at least one pick, and no more than twelve."
        return None, "Add at least three picks, and no more than twelve."
    clean = []
    for pick in picks:
        if not isinstance(pick, dict):
            return None, "A pick could not be read."
        title = clean_text(pick.get("title"), 100)
        note = clean_text(pick.get("note"), 240, newlines=True)
        kind = pick.get("kind")
        url = web_link(pick.get("url") if isinstance(pick.get("url"), str) else "")
        if not title:
            return None, "Give this pick a title."
        if not isinstance(kind, str) or kind not in KINDS:
            return None, "Choose a kind for this pick."
        if not url:
            return None, "Use a full http:// or https:// link with a domain, without spaces or login details."
        if not note:
            return None, "Add a personal note for this pick."
        clean.append({"title": title, "kind": kind, "url": url, "note": note})
    art = ART[look]
    return {
        "name": name,
        "bio": bio,
        "look": look,
        "job": "On the shared computer" if not art_job else art.get("job", "On the shared computer"),
        "picture": art["picture"],
        "ink": art["ink"],
        "tint": art["tint"],
        "caption": look,
        "picks": clean,
    }, None


def public(row):
    picks = []
    for index, pick in enumerate(json.loads(row["picks"])):
        if pick.get("hidden"):
            continue
        picks.append(
            {
                "title": pick["title"],
                "kind": pick["kind"],
                "url": pick["url"],
                "note": pick["note"],
                "index": index,
            }
        )
    return {
        "id": row["id"],
        "name": row["name"],
        "bio": row["bio"],
        "job": row["job"],
        "look": row["look"],
        "picture": row["picture"],
        "ink": row["ink"],
        "tint": row["tint"],
        "caption": row["caption"],
        "picks": picks,
        "seeded": bool(row["seeded"]),
    }


def allow(ip):
    client = key_hash(MODERATOR + ":" + ip)
    db = connect(write=True)
    try:
        if HOSTED:
            db.execute("SELECT pg_advisory_xact_lock(870013, hashtext(?))", (client,))
        now = time.time()
        db.execute("DELETE FROM writes WHERE stamp <= ?", (now - WINDOW,))
        count = db.execute("SELECT COUNT(*) AS n FROM writes WHERE client=?", (client,)).fetchone()["n"]
        if count < WRITE_LIMIT:
            db.execute("INSERT INTO writes VALUES (?,?)", (client, now))
        db.commit()
        return count < WRITE_LIMIT
    finally:
        db.close()


class Shelf(BaseHTTPRequestHandler):
    server_version = "RandomAccess"

    def client_ip(self):
        return self.client_address[0]

    def log_message(self, fmt, *args):
        return

    def send_json(self, code, payload):
        raw = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(raw)

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            return None, "Invalid length."
        if length < 0 or length > MAX_BODY:
            return None, "That is too large to save."
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return {}, None
        media = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
        if media != "application/json":
            return None, "That folder could not be read."
        try:
            body = json.loads(raw.decode())
            json.dumps(body, ensure_ascii=False).encode()
            if isinstance(body, dict):
                return body, None
            return None, "Expected an object."
        except (UnicodeError, ValueError, RecursionError):
            return None, "That folder could not be read."

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/folders":
            db = connect()
            try:
                rows = db.execute(
                    "SELECT * FROM folders WHERE hidden=0 ORDER BY created"
                ).fetchall()
            finally:
                db.close()
            return self.send_json(200, {"folders": [public(row) for row in rows]})
        if path == "/api/moderation/reports":
            if not same_secret(self.headers.get("X-Moderator-Token", ""), MODERATOR):
                return self.send_json(401, {"error": "The moderation key was not accepted."})
            db = connect()
            try:
                rows = db.execute(
                    """SELECT reports.id, reports.folder_id, reports.pick_index, reports.reason,
                              reports.created, folders.name, folders.hidden
                       FROM reports JOIN folders ON folders.id = reports.folder_id
                       WHERE reports.open=1 ORDER BY reports.created DESC"""
                ).fetchall()
            finally:
                db.close()
            return self.send_json(200, {"reports": [dict(row) for row in rows]})
        if path in ("/", "/index.html"):
            return self.send_file(ROOT / "index.html", "text/html; charset=utf-8")
        if path == "/moderation":
            return self.send_file(ROOT / "moderation.html", "text/html; charset=utf-8")
        self.send_json(404, {"error": "Not found."})

    def send_file(self, path, content_type):
        raw = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        path = urlparse(self.path).path
        ip = self.client_ip()
        if path in ("/api/folders", "/api/reports") and not allow(ip):
            return self.send_json(429, {"error": "Too many saves from this network. Wait a few minutes."})
        body, error = self.read_json()
        if error:
            return self.send_json(400, {"error": error})
        if path == "/api/folders":
            return self.create_folder(body)
        if path == "/api/reports":
            return self.create_report(body)
        parts = [part for part in path.split("/") if part]
        if len(parts) == 5 and parts[:3] == ["api", "moderation", "folders"] and parts[4] == "hide":
            return self.hide_folder(parts[3], body)
        self.send_json(404, {"error": "Not found."})

    def do_PATCH(self):
        parts = [part for part in urlparse(self.path).path.split("/") if part]
        if len(parts) != 3 or parts[:2] != ["api", "folders"]:
            return self.send_json(404, {"error": "Not found."})
        if not allow(self.client_ip()):
            return self.send_json(429, {"error": "Too many saves from this network. Wait a few minutes."})
        body, error = self.read_json()
        if error:
            return self.send_json(400, {"error": error})
        self.write_own(parts[2], body)

    def do_DELETE(self):
        parts = [part for part in urlparse(self.path).path.split("/") if part]
        if len(parts) != 3 or parts[:2] != ["api", "folders"]:
            return self.send_json(404, {"error": "Not found."})
        if not allow(self.client_ip()):
            return self.send_json(429, {"error": "Too many saves from this network. Wait a few minutes."})
        self.remove_own(parts[2])

    def owned(self, folder_id):
        db = connect(write=True)
        row = db.execute(locked("SELECT * FROM folders WHERE id=?"), (folder_id,)).fetchone()
        given = self.headers.get("X-Creator-Key", "")
        if row is None or row["hidden"] or not row["key_hash"] or not given:
            db.close()
            return None, None
        if not same_secret(row["key_hash"], key_hash(given)):
            db.close()
            return None, None
        return db, row

    def create_folder(self, body):
        folder, error = folder_from(body)
        if error:
            return self.send_json(400, {"error": error})
        creator = secrets.token_urlsafe(24)
        folder_id = secrets.token_urlsafe(9)
        db = connect(write=True)
        try:
            db.execute(
                """INSERT INTO folders
                   (id,name,bio,look,job,picture,ink,tint,caption,picks,key_hash,seeded,hidden,created)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,0,0,?)""",
                (
                    folder_id,
                    folder["name"],
                    folder["bio"],
                    folder["look"],
                    folder["job"],
                    folder["picture"],
                    folder["ink"],
                    folder["tint"],
                    folder["caption"],
                    json.dumps(folder["picks"]),
                    key_hash(creator),
                    time.time(),
                ),
            )
            row = db.execute("SELECT * FROM folders WHERE id=?", (folder_id,)).fetchone()
            db.commit()
        finally:
            db.close()
        self.send_json(201, {"folder": public(row), "creatorKey": creator})

    def write_own(self, folder_id, body):
        db, row = self.owned(folder_id)
        if row is None:
            return self.send_json(403, {"error": "This browser cannot change that folder."})
        folder, error = folder_from(body, editing=True)
        if error:
            db.close()
            return self.send_json(400, {"error": error})
        try:
            old = json.loads(row["picks"])
            blocked = {r["digest"] for r in db.execute(
                "SELECT digest FROM suppressed WHERE folder_id=?", (folder_id,))}
            blocked.update(key_hash(item["url"]) for item in old if item.get("hidden"))
            urls = [item["url"] for item in folder["picks"]]
            if any(key_hash(url) in blocked for url in urls):
                return self.send_json(409, {"error": "A moderator removed a link. Refresh before editing."})
            # Keep open pick reports attached to their URL across reordering.
            reports = db.execute(
                "SELECT id,pick_index FROM reports WHERE folder_id=? AND open=1 AND pick_index IS NOT NULL",
                (folder_id,)).fetchall()
            for report in reports:
                index = report["pick_index"]
                url = old[index]["url"] if index < len(old) else None
                if url in urls:
                    db.execute("UPDATE reports SET pick_index=? WHERE id=?", (urls.index(url), report["id"]))
                else:
                    db.execute("UPDATE reports SET open=0 WHERE id=?", (report["id"],))
            db.execute(
                """UPDATE folders SET name=?, bio=?, look=?, job=?, picture=?, ink=?, tint=?, caption=?, picks=?
                   WHERE id=?""",
                (
                    folder["name"],
                    folder["bio"],
                    folder["look"],
                    folder["job"],
                    folder["picture"],
                    folder["ink"],
                    folder["tint"],
                    folder["caption"],
                    json.dumps(folder["picks"]),
                    folder_id,
                ),
            )
            row = db.execute("SELECT * FROM folders WHERE id=?", (folder_id,)).fetchone()
            db.commit()
        finally:
            db.close()
        self.send_json(200, {"folder": public(row)})

    def remove_own(self, folder_id):
        db, row = self.owned(folder_id)
        if row is None:
            return self.send_json(403, {"error": "This browser cannot change that folder."})
        try:
            db.execute("UPDATE folders SET hidden=1 WHERE id=?", (folder_id,))
            db.execute("UPDATE reports SET open=0 WHERE folder_id=?", (folder_id,))
            db.commit()
        finally:
            db.close()
        self.send_json(200, {"ok": True})

    def create_report(self, body):
        if not isinstance(body, dict) or not isinstance(body.get("folderId"), str) or not isinstance(body.get("reason"), str) or body["reason"] not in REASONS:
            return self.send_json(400, {"error": "Choose a reason for the report."})
        folder_id = body.get("folderId")
        pick = body.get("pickIndex")
        if pick is not None and (isinstance(pick, bool) or not isinstance(pick, int) or pick < 0 or pick > 11):
            return self.send_json(400, {"error": "That pick could not be reported."})
        db = connect(write=True)
        try:
            row = db.execute(
                locked("SELECT picks FROM folders WHERE id=? AND hidden=0"), (folder_id,)
            ).fetchone()
            if row is None:
                return self.send_json(404, {"error": "That folder is not on the shelf."})
            picks = json.loads(row["picks"])
            if pick is not None and (pick >= len(picks) or picks[pick].get("hidden")):
                return self.send_json(400, {"error": "That pick could not be reported."})
            if pick is not None and "url" in body and body["url"] != picks[pick]["url"]:
                return self.send_json(409, {"error": "That pick changed. Refresh and try again."})
            db.execute(
                "INSERT INTO reports (folder_id, pick_index, reason, created, open) VALUES (?,?,?,?,1)",
                (folder_id, pick, body["reason"], time.time()),
            )
            db.commit()
        finally:
            db.close()
        self.send_json(201, {"ok": True})

    def hide_folder(self, folder_id, body):
        if not same_secret(self.headers.get("X-Moderator-Token", ""), MODERATOR):
            return self.send_json(401, {"error": "The moderation key was not accepted."})
        pick = None
        if isinstance(body, dict) and body.get("pickIndex") is not None:
            pick = body.get("pickIndex")
            if isinstance(pick, bool) or not isinstance(pick, int) or pick < 0:
                return self.send_json(400, {"error": "That pick could not be hidden."})
        db = connect(write=True)
        try:
            row = db.execute(locked("SELECT picks FROM folders WHERE id=? AND hidden=0"), (folder_id,)).fetchone()
            if row is None:
                return self.send_json(404, {"error": "That folder is not on the shelf."})
            if pick is None:
                db.execute("UPDATE folders SET hidden=1 WHERE id=?", (folder_id,))
                db.execute("UPDATE reports SET open=0 WHERE folder_id=?", (folder_id,))
            else:
                picks = json.loads(row["picks"])
                if pick >= len(picks):
                    return self.send_json(400, {"error": "That pick could not be hidden."})
                if "reportId" in body and (type(body["reportId"]) is not int or
                        not db.execute("SELECT id FROM reports WHERE folder_id=? AND pick_index=? AND id=? AND open=1",
                                       (folder_id, pick, body["reportId"])).fetchone()):
                    return self.send_json(409, {"error": "Report changed. Reload the inbox."})
                db.execute("INSERT INTO suppressed VALUES (?,?) ON CONFLICT DO NOTHING",
                           (folder_id, key_hash(picks[pick]["url"])))
                picks[pick]["hidden"] = True
                if any(not item.get("hidden") for item in picks):
                    db.execute("UPDATE folders SET picks=? WHERE id=?", (json.dumps(picks), folder_id))
                    db.execute(
                        "UPDATE reports SET open=0 WHERE folder_id=? AND pick_index=?",
                        (folder_id, pick),
                    )
                else:
                    db.execute(
                        "UPDATE folders SET hidden=1, picks=? WHERE id=?",
                        (json.dumps(picks), folder_id),
                    )
                    db.execute("UPDATE reports SET open=0 WHERE folder_id=?", (folder_id,))
            db.commit()
        finally:
            db.close()
        self.send_json(200, {"ok": True})


def main():
    initialize()
    httpd = ThreadingHTTPServer((HOST, PORT), Shelf)
    print(f"Random Access shelf at http://{HOST}:{PORT}/")
    print("Moderator key is in the environment or data/moderator-token. It is not on the page.")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
