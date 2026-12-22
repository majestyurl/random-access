#!/usr/bin/env python3
"""Shared Random Access shelf. One Python process and one sqlite file."""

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

buckets = {}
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


MODERATOR = moderator_token()


def connect():
    DATA.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(
        """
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
          created REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS reports (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          folder_id TEXT NOT NULL,
          pick_index INTEGER,
          reason TEXT NOT NULL,
          created REAL NOT NULL,
          open INTEGER NOT NULL DEFAULT 1
        );
        """
    )
    return db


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
    db.commit()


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
    return secrets.compare_digest(left, right)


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


def folder_from(body, art_job=False):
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
    if not isinstance(picks, list) or not 3 <= len(picks) <= MAX_PICKS:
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
        if kind not in KINDS:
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
    now = time.time()
    recent = [stamp for stamp in buckets.get(ip, []) if now - stamp < WINDOW]
    if len(recent) >= WRITE_LIMIT:
        buckets[ip] = recent
        return False
    recent.append(now)
    buckets[ip] = recent
    return True


class Shelf(BaseHTTPRequestHandler):
    server_version = "RandomAccess"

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
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length < 0 or length > MAX_BODY:
            return None, "That is too large to save."
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return {}, None
        media = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
        if media != "application/json":
            return None, "That folder could not be read."
        try:
            return json.loads(raw.decode()), None
        except (UnicodeError, json.JSONDecodeError):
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
        ip = self.client_address[0]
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
        if not allow(self.client_address[0]):
            return self.send_json(429, {"error": "Too many saves from this network. Wait a few minutes."})
        body, error = self.read_json()
        if error:
            return self.send_json(400, {"error": error})
        self.write_own(parts[2], body)

    def do_DELETE(self):
        parts = [part for part in urlparse(self.path).path.split("/") if part]
        if len(parts) != 3 or parts[:2] != ["api", "folders"]:
            return self.send_json(404, {"error": "Not found."})
        if not allow(self.client_address[0]):
            return self.send_json(429, {"error": "Too many saves from this network. Wait a few minutes."})
        self.remove_own(parts[2])

    def owned(self, folder_id):
        db = connect()
        row = db.execute("SELECT * FROM folders WHERE id=?", (folder_id,)).fetchone()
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
        db = connect()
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
            db.commit()
            row = db.execute("SELECT * FROM folders WHERE id=?", (folder_id,)).fetchone()
        finally:
            db.close()
        self.send_json(201, {"folder": public(row), "creatorKey": creator})

    def write_own(self, folder_id, body):
        db, row = self.owned(folder_id)
        if row is None:
            return self.send_json(403, {"error": "This browser cannot change that folder."})
        folder, error = folder_from(body)
        if error:
            db.close()
            return self.send_json(400, {"error": error})
        try:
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
            db.commit()
            row = db.execute("SELECT * FROM folders WHERE id=?", (folder_id,)).fetchone()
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
        if not isinstance(body, dict) or body.get("reason") not in REASONS:
            return self.send_json(400, {"error": "Choose a reason for the report."})
        folder_id = body.get("folderId")
        pick = body.get("pickIndex")
        if pick is not None and (isinstance(pick, bool) or not isinstance(pick, int) or pick < 0 or pick > 11):
            return self.send_json(400, {"error": "That pick could not be reported."})
        db = connect()
        try:
            row = db.execute(
                "SELECT picks FROM folders WHERE id=? AND hidden=0", (folder_id,)
            ).fetchone()
            if row is None:
                return self.send_json(404, {"error": "That folder is not on the shelf."})
            if pick is not None and pick >= len(json.loads(row["picks"])):
                return self.send_json(400, {"error": "That pick could not be reported."})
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
        db = connect()
        try:
            row = db.execute("SELECT picks FROM folders WHERE id=?", (folder_id,)).fetchone()
            if row is None:
                return self.send_json(404, {"error": "That folder is not on the shelf."})
            if pick is None:
                db.execute("UPDATE folders SET hidden=1 WHERE id=?", (folder_id,))
                db.execute("UPDATE reports SET open=0 WHERE folder_id=?", (folder_id,))
            else:
                picks = json.loads(row["picks"])
                if pick >= len(picks):
                    return self.send_json(400, {"error": "That pick could not be hidden."})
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
    db = connect()
    try:
        seed(db)
        load_art(db)
    finally:
        db.close()
    httpd = ThreadingHTTPServer((HOST, PORT), Shelf)
    print(f"Random Access shelf at http://{HOST}:{PORT}/")
    print("Moderator key is in the environment or data/moderator-token. It is not on the page.")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
