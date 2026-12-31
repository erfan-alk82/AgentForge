import json
import os
import sqlite3
import subprocess
import tempfile
from pathlib import Path

import httpx
import agentforge

root = Path(__file__).resolve().parents[1]
assert agentforge.__version__ == json.loads((root / "tauri.conf.json").read_text())["version"]
python = root / "payload/runtime" / ("python.exe" if os.name == "nt" else "bin/python3")
cmd = [python, "-I", "-B", root / "server.py"]
with tempfile.TemporaryDirectory() as tmp:
    env = {k: v for k, v in os.environ.items() if not k.startswith("AGENTFORGE_")}
    env["AGENTFORGE_DATA_DIR"] = tmp
    previous = None
    for _ in range(2):
        with subprocess.Popen([*cmd, root.parent / "frontend/dist"], env=env, cwd=tmp,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
            try:
                line = next(s for s in proc.stdout if s.startswith("READY "))
                _, port, nonce = line.split()
                token = (Path(tmp) / "auth-token").read_text().strip()
                assert token and previous != token
                previous = token
                origin = "http://127.0.0.1:" + port
                assert next(s for s in proc.stdout if s.startswith("STATUS ")).strip() == (
                    "STATUS [0, 0, false]"
                )
                with httpx.Client(base_url=origin, trust_env=False) as client:
                    url = "/api/v1/monitoring/summary"
                    assert client.get(url).status_code == 401
                    launch = "/launch/" + nonce
                    assert client.get(launch).status_code == 303
                    assert client.get(launch).status_code == 404
                    assert client.get("/").status_code == 200
                    assert client.get(url).json()["active_runs"] == 0
                    assert client.get(url, headers={"Origin": "https://example.org"}).status_code == 403
                copy = Path(tmp) / (port + ".db")
                subprocess.run([*cmd, "--backup", copy], check=True, env=env)
                db = sqlite3.connect(copy)
                assert db.execute("pragma integrity_check").fetchone() == ("ok",)
                db.close()
                with httpx.Client(base_url=origin, cookies=client.cookies, trust_env=False) as events:
                    with events.stream("GET", "/api/v1/events") as stream:
                        assert stream.status_code == 200
                        assert stream.headers["content-type"].startswith("text/event-stream")
                        proc.stdin.close()
                        stream.read()  # EOF must arrive without aborting the response.
            finally:
                proc.stdin.close()
                try:
                    assert proc.wait(15) == 0
                except subprocess.TimeoutExpired:
                    proc.kill()
                    raise
