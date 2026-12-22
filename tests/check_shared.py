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
TOKEN = os.urandom(24).hex()
EVIDENCE = ROOT / "tests" / "evidence"


def request(method, path, body=None, headers=None, content_type="application/json"):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if content_type:
        req.add_header("Content-Type", content_type)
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
    script = "tests/function_worker.py" if "--function" in sys.argv else "server.py"
    proc = subprocess.Popen(
        [sys.executable, str(ROOT / script)],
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
    stop(proc)
    raise SystemExit(proc.stderr.read().decode())


def stop(proc):
    proc.send_signal(signal.SIGTERM)
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()


def check_short_edits():
    # Independent network budget so this scenario never consumes the browser suite's quota.
    with tempfile.TemporaryDirectory() as data:
        proc = start(data)
        try:
            picks = [dict(title=str(i), kind="Website", url=f"https://example.org/{i}", note="why")
                     for i in range(3)]
            draft = dict(name="Owner", bio="Before", look="Mint", picks=picks)
            short = dict(draft, bio="After", picks=picks[1:])
            assert request("POST", "/api/folders", short)[0] == 400
            status, saved = request("POST", "/api/folders", draft)
            assert status == 201
            fid = saved["folder"]["id"]
            path = "/api/folders/" + fid
            owner = {"X-Creator-Key": saved["creatorKey"]}
            mod = {"X-Moderator-Token": TOKEN}
            hide = f"/api/moderation/folders/{fid}/hide"
            for i in (0, 2):
                report = dict(folderId=fid, pickIndex=i, reason="other", url=picks[i]["url"])
                assert request("POST", "/api/reports", report)[0] == 201
            assert request("POST", hide, {"pickIndex": 0}, mod)[0] == 200
            status, result = request("PATCH", path, short, owner)
            assert status == 200, (status, result)
            assert result["folder"]["bio"] == "After" and len(result["folder"]["picks"]) == 2
            assert request("PATCH", path, draft, owner)[0] == 409
            status, inbox = request("GET", "/api/moderation/reports", headers=mod)
            assert status == 200 and [r["pick_index"] for r in inbox["reports"]] == [1]
            assert request("POST", hide, {"pickIndex": 1}, mod)[0] == 200
            one = dict(short, picks=picks[1:2])
            assert request("PATCH", path, one, owner)[0] == 200
            assert request("PATCH", path, short, owner)[0] == 409
            assert request("PATCH", path, dict(one, picks=[]), owner)[0] == 400
            assert request("PATCH", path, dict(one, picks=picks[1:2]*13), owner)[0] == 400
            visible = next(f for f in request("GET", "/api/folders")[1]["folders"] if f["id"] == fid)
            assert [item["url"] for item in visible["picks"]] == [picks[1]["url"]]
        finally:
            stop(proc)


def main():
    check_short_edits()
    data = Path(tempfile.mkdtemp(prefix="ra-shelf-"))
    proc = start(data)
    notes = ["API accepts two and one after hides, keeps report targets, rejects short creation, hidden URLs, zero and thirteen"]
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
            {"name": "Ada", "bio": "because", "look": "Mint", "picks": [
                {"title": "A", "kind": "Song", "url": "https://example.com:65536/", "note": "n"},
                {"title": "B", "kind": "Song", "url": "https://example.com/a", "note": "n"},
                {"title": "C", "kind": "Song", "url": "https://example.com/b", "note": "n"},
            ]},
        ]
        for case in bad_cases:
            code, body = request("POST", "/api/folders", case)
            assert code == 400 and body.get("error"), body
        notes.append("empty, script link, blocklist, empty port and port 65536 refused")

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

        code, bad_pick = request("POST", "/api/reports", {"folderId": folder_id, "pickIndex": True, "reason": "scam"})
        assert code == 400, bad_pick
        plain = urllib.request.Request(
            BASE + "/api/folders",
            data=json.dumps(good).encode(),
            method="POST",
            headers={"Content-Type": "text/plain"},
        )
        try:
            urllib.request.urlopen(plain, timeout=5)
            raise AssertionError("plain text body was accepted")
        except urllib.error.HTTPError as err:
            assert err.code == 400, err.code
        notes.append("boolean pick index and plain-text folder body refused")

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

        ghost = {
            "name": "Ghost Folder",
            "bio": "going away",
            "look": "Mint",
            "picks": good["picks"],
        }
        code, ghosted = request("POST", "/api/folders", ghost)
        assert code == 201, ghosted
        gid = ghosted["folder"]["id"]
        code, reported = request("POST", "/api/reports", {"folderId": gid, "pickIndex": 0, "reason": "malware"})
        assert code == 201, reported
        code, removed = request("DELETE", f"/api/folders/{gid}", headers={"X-Creator-Key": ghosted["creatorKey"]})
        assert code == 200, removed
        code, inbox = request("GET", "/api/moderation/reports", headers={"X-Moderator-Token": TOKEN})
        assert code == 200 and all(item["folder_id"] != gid for item in inbox["reports"]), inbox
        notes.append("removing your own folder closes its reports")
        code, still = request("GET", "/api/folders")
        assert code == 200 and len(still["folders"]) == 5, still
        notes.append("the shelf still answers after a folder is removed")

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
            page_a.get_by_role("button", name="Remove pick 3").click()
            page_a.locator("button[type=submit]").click()
            assert "three" in page_a.locator("#error").inner_text()
            page_a.locator("#add").click()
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

            folder_id_ui = page_a.evaluate("() => people.find(folder => folder.name === 'second browser').id")
            page_a.evaluate("() => showFolder(people.findIndex(folder => folder.name === 'second browser'))")
            code, _ = request(
                "POST",
                f"/api/moderation/folders/{folder_id_ui}/hide",
                {"pickIndex": 0},
                headers={"X-Moderator-Token": TOKEN},
            )
            assert code == 200
            page_a.evaluate("() => window.dispatchEvent(new Event('focus'))")
            page_a.wait_for_function(
                "() => document.querySelectorAll('#items a').length === 2 && !document.body.textContent.includes('One <img')"
            )
            notes.append("an open tab dropped a hidden pick when the window focused")
            page_a.get_by_role("button", name="Edit my folder").click()
            assert rows.count() == 2
            page_a.locator("#why").fill("Edited after moderation")
            page_a.locator("button[type=submit]").click()
            page_a.locator("#owner p", has_text="Edited after moderation").wait_for(timeout=4000)
            assert page_a.locator("#items a").count() == 2
            notes.append("browser rejects two on create and saves a bio with two after moderation")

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
            page_b.evaluate("() => { const i = people.findIndex(folder => folder.name === 'second browser'); showFolder(i); }")
            page_b.evaluate("() => window.dispatchEvent(new Event('focus'))")
            page_b.wait_for_function("() => $('#folder').hidden && !people.some(folder => folder.name === 'second browser')")
            notes.append("an open tab dropped a hidden folder on focus, without a reload")

            narrow = browser.new_context(viewport={"width": 320, "height": 640})
            page_k = narrow.new_page()
            page_k.goto(BASE, wait_until="domcontentloaded")
            page_k.wait_for_function("() => document.documentElement.dataset.ready === '1'")
            def boxes(page):
                return page.evaluate("""() => {
                  const shown = el => {
                    if (el.closest('[hidden]')) return false;
                    const style = getComputedStyle(el);
                    if (style.display === 'none' || style.visibility === 'hidden') return false;
                    const box = el.getBoundingClientRect();
                    return box.width > 0 && box.height > 0;
                  };
                  const bad = [...document.querySelectorAll('button,a,input,select,textarea')].filter(shown).filter(el => {
                    const box = el.getBoundingClientRect();
                    return box.width < 44 || box.height < 44;
                  }).map(el => ({id: el.id, text: (el.textContent || '').trim().slice(0, 40), w: Math.round(el.getBoundingClientRect().width), h: Math.round(el.getBoundingClientRect().height)}));
                  const report = document.querySelector('.owner-tools button');
                  const box = report ? report.getBoundingClientRect() : null;
                  return {overflow: document.documentElement.scrollWidth > innerWidth + 1, bad, report: box && {w: Math.round(box.width), h: Math.round(box.height)}};
                }""")

            layout = boxes(page_k)
            assert layout["overflow"] is False and layout["bad"] == [], layout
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
            open_layout = boxes(page_k)
            assert open_layout["overflow"] is False and open_layout["bad"] == [], open_layout
            assert open_layout["report"]["w"] >= 120 and 44 <= open_layout["report"]["h"] <= 80, open_layout
            page_k.locator("text=Report this folder").click()
            cancel = page_k.locator("#cancelReport").bounding_box()
            assert cancel["width"] >= 44 and cancel["height"] >= 44, cancel
            page_k.locator("#cancelReport").click()
            for width in (360, 390):
                page_k.set_viewport_size({"width": width, "height": 700})
                page_k.evaluate("() => showFolder(0)")
                sized = boxes(page_k)
                assert sized["overflow"] is False and sized["bad"] == [], (width, sized)
                assert sized["report"]["w"] >= 120 and 44 <= sized["report"]["h"] <= 80, (width, sized)
            page_k.set_viewport_size({"width": 320, "height": 640})
            page_k.evaluate("() => showFolder(0)")
            for _ in range(12):
                page_k.keyboard.press("Tab")
                kind = page_k.evaluate("() => document.activeElement.tagName")
                if kind == "A":
                    break
            assert page_k.evaluate("() => document.activeElement.tagName") == "A"
            assert "spotify.com" in page_k.evaluate("() => document.activeElement.querySelector('small').textContent") or "http" in page_k.evaluate("() => document.activeElement.href")
            notes.append("320, 360 and 390px keep 44px targets, including the report row and Cancel")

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
            for width in (320, 360, 390):
                page_key.set_viewport_size({"width": width, "height": 700})
                owned = boxes(page_key)
                labels = page_key.evaluate("""() => [...document.querySelectorAll('.owner-tools button')].map(el => {
                  const box = el.getBoundingClientRect();
                  return {text: el.textContent.trim(), w: Math.round(box.width), h: Math.round(box.height)};
                })""")
                assert owned["overflow"] is False and owned["bad"] == [], (width, owned, labels)
                assert [item["text"] for item in labels] == ["Report this folder", "Edit my folder", "Remove for everyone"], labels
                assert all(item["w"] >= 120 and 44 <= item["h"] <= 80 for item in labels), (width, labels)
            page_key.set_viewport_size({"width": 1280, "height": 800})
            page_b.evaluate("() => window.dispatchEvent(new Event('focus'))")
            page_b.wait_for_function("() => people.some(folder => folder.name === 'keys only')")
            notes.append("a folder saved with the keyboard showed up in the other browser")
            key_id = page_key.evaluate("() => people.find(folder => folder.name === 'keys only').id")
            page_key.locator("text=Report this folder").click()
            page_key.locator("#sendReport").click()
            page_key.locator("#reportStatus").wait_for()
            page_key.locator("#cancelReport").click()
            page_key.locator("text=Remove for everyone").click()
            page_key.locator("text=Yes, remove it for everyone").click()
            page_key.wait_for_function("() => document.activeElement.id === 'make'")
            code, inbox = request("GET", "/api/moderation/reports", headers={"X-Moderator-Token": TOKEN})
            assert code == 200 and all(item["folder_id"] != key_id for item in inbox["reports"]), inbox
            notes.append("removing your folder returns focus to Make a folder and closes the report")
            page_hold = two.new_page()
            page_hold.goto(BASE, wait_until="domcontentloaded")
            page_hold.wait_for_function("() => document.documentElement.dataset.ready === '1'")
            held = page_hold.evaluate("() => { showFolder(0); return people[0].id; }")
            code, _ = request("POST", f"/api/moderation/folders/{held}/hide", {}, headers={"X-Moderator-Token": TOKEN})
            assert code == 200
            page_hold.locator("#shuffle").click()
            page_hold.wait_for_function("id => !people.some(folder => folder.id === id)", arg=held)
            notes.append("shuffle reloads the shelf, so a hidden folder cannot be drawn again")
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
