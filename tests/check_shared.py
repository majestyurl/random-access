#!/usr/bin/env python3
"""Two-browser proof for the shared shelf. Leaves evidence in tests/evidence/."""

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PORT = "8807"
BASE = f"http://127.0.0.1:{PORT}"
TOKEN = "local-test-token"
EVIDENCE = ROOT / "tests" / "evidence"


def request(method, path, body=None, headers=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    for key, value in (headers or {}).items():
        req.add_header(key, value)
    try:
        with urllib.request.urlopen(req, timeout=5) as res:
            return res.status, json.loads(res.read().decode())
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode())


def start(data):
    env = os.environ.copy()
    env.update({"RA_DATA": str(data), "RA_PORT": PORT, "RA_HOST": "127.0.0.1", "RA_MODERATOR_TOKEN": TOKEN})
    proc = subprocess.Popen(
        [sys.executable, str(ROOT / "server.py")],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    for _ in range(50):
        try:
            request("GET", "/api/folders")
            return proc
        except Exception:
            time.sleep(0.05)
    raise SystemExit(proc.stderr.read().decode())


def stop(proc):
    proc.send_signal(signal.SIGTERM)
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()


def main():
    data = Path(tempfile.mkdtemp(prefix="ra-shelf-"))
    proc = start(data)
    notes = []
    try:
        status, payload = request("GET", "/api/folders")
        assert status == 200 and len(payload["folders"]) == 5, payload
        assert all("creatorKey" not in folder and "key_hash" not in folder for folder in payload["folders"])
        notes.append("five sample folders, no creator key in the list")

        bad_cases = [
            {"name": "", "bio": "because", "look": "Mint", "picks": []},
            {"name": "<script>alert(1)</script>", "bio": "because", "look": "Mint", "picks": [
                {"title": "A", "kind": "Song", "url": "javascript:alert(1)", "note": "n"},
                {"title": "B", "kind": "Song", "url": "https://example.com/a", "note": "n"},
                {"title": "C", "kind": "Song", "url": "https://example.com/b", "note": "n"},
            ]},
            {"name": "Ada", "bio": "because", "look": "Mint", "picks": [
                {"title": "A", "kind": "Song", "url": "https://malware.test/a", "note": "n"},
                {"title": "B", "kind": "Song", "url": "https://example.com/a", "note": "n"},
                {"title": "C", "kind": "Song", "url": "https://example.com/b", "note": "n"},
            ]},
            {"name": "Ada", "bio": "because", "look": "Mint", "picks": [
                {"title": "A", "kind": "Song", "url": "https://example.com:", "note": "n"},
                {"title": "B", "kind": "Song", "url": "https://example.com/a", "note": "n"},
                {"title": "C", "kind": "Song", "url": "https://example.com/b", "note": "n"},
            ]},
        ]
        for case in bad_cases:
            code, body = request("POST", "/api/folders", case)
            assert code == 400 and body.get("error"), body
        notes.append("empty, script link, blocklist and empty port refused")

        huge = {"name": "Ada", "bio": "x" * 5000, "look": "Mint", "picks": []}
        code, body = request("POST", "/api/folders", huge)
        assert code == 400, body
        notes.append("oversized note refused")

        good = {
            "name": "<img src=x onerror=alert(1)>",
            "bio": "Notes & quotes <script>",
            "look": "Mint",
            "picks": [
                {"title": "Sea", "kind": "Song", "url": "https://open.spotify.com/track/sea", "note": "A & B <i>"},
                {"title": "Clip", "kind": "Video", "url": "https://www.youtube.com/watch?v=abc", "note": "why"},
                {"title": "Page", "kind": "Website", "url": "https://example.com:443/x", "note": "ok"},
            ],
        }
        code, created = request("POST", "/api/folders", good)
        assert code == 201 and created["creatorKey"] and created["folder"]["name"].startswith("<img"), created
        folder_id = created["folder"]["id"]
        creator = created["creatorKey"]
        assert "<script>" in created["folder"]["bio"] and "<i>" in created["folder"]["picks"][0]["note"]
        notes.append("html-looking name, note and bio stored as text")

        edited = dict(good)
        edited["bio"] = "edited on the shared shelf"
        code, patched = request(
            "PATCH", f"/api/folders/{folder_id}", edited, headers={"X-Creator-Key": creator}
        )
        assert code == 200 and patched["folder"]["bio"] == "edited on the shared shelf", patched
        code, wrong = request(
            "PATCH", f"/api/folders/{folder_id}", edited, headers={"X-Creator-Key": "not-the-key"}
        )
        assert code == 403, wrong
        notes.append("creator key can edit; a wrong key cannot")

        stop(proc)
        proc = start(data)
        code, again = request("GET", "/api/folders")
        assert code == 200 and any(folder["id"] == folder_id and folder["bio"] == "edited on the shared shelf" for folder in again["folders"])
        notes.append("folder survived a server restart")

        code, _ = request("POST", "/api/reports", {"folderId": folder_id, "pickIndex": 0, "reason": "scam"})
        assert code == 201
        code, hidden_pick = request(
            "POST",
            f"/api/moderation/folders/{folder_id}/hide",
            {"pickIndex": 0},
            headers={"X-Moderator-Token": TOKEN},
        )
        assert code == 200 and hidden_pick["ok"], hidden_pick
        code, trimmed = request("GET", "/api/folders")
        kept = next(folder for folder in trimmed["folders"] if folder["id"] == folder_id)
        assert len(kept["picks"]) == 2 and all(pick["title"] != "Sea" for pick in kept["picks"]), kept
        notes.append("hiding one pick removed only that pick")

        code, inbox = request("GET", "/api/moderation/reports", headers={"X-Moderator-Token": TOKEN})
        assert code == 200
        code, denied = request("GET", "/api/moderation/reports", headers={"X-Moderator-Token": "nope"})
        assert code == 401
        code, hidden = request(
            "POST", f"/api/moderation/folders/{folder_id}/hide", {}, headers={"X-Moderator-Token": TOKEN}
        )
        assert code == 200 and hidden["ok"]
        code, after = request("GET", "/api/folders")
        assert all(folder["id"] != folder_id for folder in after["folders"])
        notes.append("report then hide removed the folder from the shelf")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            one = browser.new_context()
            two = browser.new_context()
            page_a = one.new_page()
            page_b = two.new_page()
            page_a.goto(BASE, wait_until="domcontentloaded")
            page_a.wait_for_function("() => document.documentElement.dataset.ready === '1'")
            page_a.locator("#make").click()
            page_a.locator("button[type=submit]").click()
            assert "name" in page_a.locator("#error").inner_text().lower()
            page_a.locator("#handle").fill("Ada")
            page_a.locator("#why").fill("because it should stay")
            page_a.locator("#look").select_option("Mint")
            first = page_a.locator("#rows fieldset").nth(0)
            first.locator(".title").fill("Bad")
            first.locator(".kind").select_option("Song")
            first.locator(".url").fill("javascript:alert(1)")
            first.locator(".note").fill("no")
            for index, url in enumerate(("https://example.com/a", "https://malware.test/a"), start=1):
                row = page_a.locator("#rows fieldset").nth(index)
                row.locator(".title").fill("T")
                row.locator(".kind").select_option("Website")
                row.locator(".url").fill(url)
                row.locator(".note").fill("n")
            page_a.locator("button[type=submit]").click()
            assert "http://" in page_a.locator("#error").inner_text()
            first.locator(".url").fill("https://example.com:")
            page_a.locator("button[type=submit]").click()
            assert "http://" in page_a.locator("#error").inner_text()
            notes.append("blank name, script link, blocklist and empty port stay on the form")

            page_a.locator("#handle").fill("second browser")
            page_a.locator("#why").fill("so the other window can see it <script>")
            page_a.locator("#look").select_option("Mint")
            rows = page_a.locator("#rows fieldset")
            picks = [
                ("One <img src=x onerror=alert(1)>", "Song", "https://open.spotify.com/track/one", "first note <b>"),
                ("Two", "Video", "https://www.youtube.com/watch?v=two", "second note"),
                ("Three", "Website", "https://example.com/three", "third note"),
            ]
            for index, (title, kind, url, note) in enumerate(picks):
                row = rows.nth(index)
                row.locator(".title").fill(title)
                row.locator(".kind").select_option(kind)
                row.locator(".url").fill(url)
                row.locator(".note").fill(note)
            page_a.locator("button[type=submit]").click()
            page_a.wait_for_function("() => document.querySelector('#name') && document.querySelector('#name').textContent.includes('second browser')")
            shown = page_a.locator("#name").inner_text()
            assert "second browser" in shown
            owner_html = page_a.locator("#owner p").inner_html()
            title_html = page_a.locator("#items strong").first.inner_html()
            note_html = page_a.locator("#items em").first.inner_html()
            assert "<script>" not in owner_html and "&lt;script&gt;" in owner_html
            assert "<img" not in title_html.lower() and "&lt;img" in title_html
            assert "<b>" not in note_html and "&lt;b&gt;" in note_html
            host = page_a.locator("#items small").first.inner_text()
            assert "open.spotify.com" in host
            page_b.goto(BASE, wait_until="domcontentloaded")
            page_b.wait_for_function("() => document.documentElement.dataset.ready === '1'")
            names = page_b.evaluate("() => people.map(folder => folder.name)")
            assert "second browser" in names, names
            notes.append("folder made in one browser showed up in a second, with text escaped")

            odds = page_b.evaluate("""() => {
              const count = people.length;
              const steps = count * (count - 1) * 200;
              const expectDesk = steps / count;
              const expectOther = steps / (count - 1);
              let fails = 0;
              for (let i = -1; i < count; i++) {
                const bins = Array(count).fill(0);
                for (let n = 0; n < steps; n++) bins[drawIndex(count, i, () => n / steps)]++;
                bins.forEach((v, k) => { if (v !== (i < 0 ? expectDesk : k === i ? 0 : expectOther)) fails++; });
              }
              return {count, fails};
            }""")
            assert odds["fails"] == 0 and odds["count"] == 6, odds
            notes.append("six folders, equal odds, no self-repeat")

            page_a.locator("text=Report this folder").click()
            page_a.locator("#sendReport").click()
            page_a.locator("#reportStatus").wait_for()
            assert "Report sent" in page_a.locator("#reportStatus").inner_text()
            page_m = one.new_page()
            page_m.goto(BASE + "/moderation")
            page_m.locator("#key").fill(TOKEN)
            page_m.locator("#load").click()
            page_m.locator("li", has_text="second browser").locator("text=Hide the folder for everyone").click()
            page_m.locator("#status", has_text="Hidden for everyone").wait_for()
            page_b.reload(wait_until="domcontentloaded")
            page_b.wait_for_function("() => document.documentElement.dataset.ready === '1'")
            gone = page_b.evaluate("() => people.map(folder => folder.name)")
            assert "second browser" not in gone, gone
            notes.append("moderator hide removed it from the other browser")

            narrow = browser.new_context(viewport={"width": 320, "height": 640})
            page_k = narrow.new_page()
            page_k.goto(BASE, wait_until="domcontentloaded")
            page_k.wait_for_function("() => document.documentElement.dataset.ready === '1'")
            layout = page_k.evaluate("""() => ({
              overflow: document.documentElement.scrollWidth > innerWidth + 1,
              targets: [...document.querySelectorAll('button,a,input,select,textarea')].filter(el => !el.hidden && el.offsetParent && el.getBoundingClientRect().height < 44).length
            })""")
            assert layout["overflow"] is False and layout["targets"] == 0, layout
            focused = []
            for _ in range(4):
                page_k.keyboard.press("Tab")
                focused.append(page_k.evaluate("() => document.activeElement.id || document.activeElement.getAttribute('aria-label') || document.activeElement.textContent.trim().slice(0,40)"))
            assert focused[0] == "art", focused
            for _ in range(3):
                page_k.keyboard.press("Shift+Tab")
            assert page_k.evaluate("() => document.activeElement.id") == "art"
            page_k.keyboard.press("Enter")
            page_k.wait_for_function("() => document.querySelector('#name') && document.querySelector('#name').textContent.length > 0")
            open_layout = page_k.evaluate("""() => ({
              overflow: document.documentElement.scrollWidth > innerWidth + 1,
              targets: [...document.querySelectorAll('button,a,input,select,textarea')].filter(el => !el.hidden && el.offsetParent && el.getBoundingClientRect().height < 44).map(el => (el.id || el.textContent || '').trim().slice(0, 40))
            })""")
            assert open_layout["overflow"] is False and open_layout["targets"] == [], open_layout
            for _ in range(12):
                page_k.keyboard.press("Tab")
                kind = page_k.evaluate("() => document.activeElement.tagName")
                if kind == "A":
                    break
            assert page_k.evaluate("() => document.activeElement.tagName") == "A"
            assert "spotify.com" in page_k.evaluate("() => document.activeElement.querySelector('small').textContent") or "http" in page_k.evaluate("() => document.activeElement.href")
            notes.append("320px has no sideways scroll and 44px targets; keyboard opens a folder and reaches a pick")

            wide = browser.new_context(viewport={"width": 1280, "height": 800})
            page_key = wide.new_page()
            page_key.goto(BASE, wait_until="domcontentloaded")
            page_key.wait_for_function("() => document.documentElement.dataset.ready === '1'")
            for _ in range(3):
                page_key.keyboard.press("Tab")
            assert page_key.evaluate("() => document.activeElement.id") == "make"
            page_key.keyboard.press("Enter")
            page_key.locator("#handle").wait_for()
            page_key.wait_for_function("() => document.activeElement.id === 'handle'")
            page_key.keyboard.type("keys only")
            page_key.keyboard.press("Tab")
            page_key.keyboard.type("saved from the keyboard")
            page_key.keyboard.press("Tab")
            page_key.keyboard.press("Tab")
            page_key.keyboard.type("Key one")
            page_key.keyboard.press("Tab")
            page_key.keyboard.press("Tab")
            page_key.keyboard.type("https://example.com/key-one")
            page_key.keyboard.press("Tab")
            page_key.keyboard.type("note one")
            page_key.keyboard.press("Tab")
            page_key.keyboard.press("Tab")
            page_key.keyboard.type("Key two")
            page_key.keyboard.press("Tab")
            page_key.keyboard.press("Tab")
            page_key.keyboard.type("https://example.com/key-two")
            page_key.keyboard.press("Tab")
            page_key.keyboard.type("note two")
            page_key.keyboard.press("Tab")
            page_key.keyboard.press("Tab")
            page_key.keyboard.type("Key three")
            page_key.keyboard.press("Tab")
            page_key.keyboard.press("Tab")
            page_key.keyboard.type("https://example.com/key-three")
            page_key.keyboard.press("Tab")
            page_key.keyboard.type("note three")
            page_key.keyboard.press("Tab")
            page_key.keyboard.press("Tab")
            page_key.keyboard.press("Tab")
            assert page_key.evaluate("() => document.activeElement.textContent.includes('Save folder')")
            page_key.keyboard.press("Enter")
            page_key.wait_for_function("() => document.querySelector('#name') && document.querySelector('#name').textContent.includes('keys only')")
            page_b.reload(wait_until="domcontentloaded")
            page_b.wait_for_function("() => document.documentElement.dataset.ready === '1'")
            assert "keys only" in page_b.evaluate("() => people.map(folder => folder.name)")
            notes.append("a folder saved with the keyboard showed up in the other browser")
            browser.close()
    finally:
        stop(proc)
        shutil.rmtree(data, ignore_errors=True)

    EVIDENCE.mkdir(parents=True, exist_ok=True)
    report = EVIDENCE / "shared-report.txt"
    notes.append(
        "Not checked here: Firefox, Safari, a phone touch screen, a screen reader, "
        "the operating system’s reduced-motion switch, real pages after a link click, "
        "playing every pick, and a public address. This run stayed on this computer."
    )
    report.write_text("\n".join(notes) + "\n")
    print("\n".join(notes))


if __name__ == "__main__":
    main()
