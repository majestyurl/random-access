"""Two independent cold starts, one temporary store. Run as a script."""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ports = (8811, 8812)
token = os.urandom(24).hex()
mod = {"X-Moderator-Token": token}
folder = dict(name="Worker", bio="Books", look="Mint", picks=[
    dict(title=str(i), kind="Book", note="read", url=f"https://example.org/{i}")
    for i in range(4)])


def call(i, path, body=None, headers=None, method=None, ip="192.0.2.1"):
    req = urllib.request.Request(f"http://127.0.0.1:{ports[i % 2]}/api/" + path,
            data=None if body is None else json.dumps(body).encode(), method=method,
            headers={"Content-Type": "application/json", "X-Vercel-Forwarded-For": ip,
                     **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=10) as res:
            return res.status, json.load(res)
    except urllib.error.HTTPError as err:
        return err.code, json.load(err)


def check(pool):
    for i in range(2):
        for _ in range(100):
            try:
                assert len(call(i, "folders")[1]["folders"]) == 5
                break
            except urllib.error.URLError:
                time.sleep(.05)
        else:
            raise RuntimeError("Worker did not start")
    data = call(0, "folders", folder)[1]
    fid = data["folder"]["id"]
    owner = {"X-Creator-Key": data["creatorKey"]}
    hide = f"moderation/folders/{fid}/hide"
    report = dict(folderId=fid, reason="other", pickIndex=0)
    assert call(1, "reports", report)[0] == 201
    assert call(0, "moderation/reports")[0] == 401
    inbox = lambda: call(0, "moderation/reports", headers=mod)[1]["reports"]
    rid = inbox()[0]["id"]
    edited = dict(folder, picks=folder["picks"][::-1])
    assert call(1, "folders/"+fid, edited, owner, "PATCH")[0] == 200
    assert inbox()[0]["pick_index"] == 3
    assert call(0, hide, dict(pickIndex=0, reportId=rid), mod)[0] == 409
    assert call(1, "reports", dict(report, url=folder["picks"][0]["url"]))[0] == 409
    assert list(pool.map(lambda i: call(i, hide, dict(pickIndex=i), mod)[0], [2, 3])) == [200, 200]
    assert not inbox()
    assert call(0, "folders/"+fid, folder, owner, "PATCH")[0] == 409
    assert len(next(f for f in call(1, "folders")[1]["folders"] if f["id"] == fid)["picks"]) == 2
    jobs = [pool.submit(call, i, "reports", report) for i in range(8)]
    assert call(1, "folders/"+fid, headers=owner, method="DELETE")[0] == 200
    assert all(j.result()[0] in (201, 404) for j in jobs) and not inbox()
    print("Two workers passed seed, stale targets, parallel hides, stale edit and report/removal race")
    statuses = list(pool.map(lambda i: call(i, "folders", {}, ip="192.0.2.2")[0], range(36)))
    assert statuses.count(400) == 30 and statuses.count(429) == 6, statuses
    assert call(1, "folders", {}, ip="192.0.2.3")[0] == 400
    print("Shared limit passed, 30 admitted and 6 refused, second client independent")


with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(6) as pool:
    result = subprocess.run([sys.executable, "-c", "import api.shelf"], cwd=ROOT,
                            env={"RA_DATA": tmp}, capture_output=True)
    assert result.returncode and b"Missing shelf configuration" in result.stderr and not list(Path(tmp).iterdir())
    workers = []
    try:
        for port in ports:
            workers.append(subprocess.Popen([sys.executable, "tests/function_worker.py"], cwd=ROOT,
                env=dict(os.environ, RA_PORT=str(port), RA_DATA=tmp, RA_MODERATOR_TOKEN=token)))
        check(pool)
    finally:
        for worker in workers:
            worker.terminate()
            worker.wait()
