"""Check the real packaged app and retain a marker between two installs."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

profile = Path(tempfile.gettempdir()) / "agentforge-desktop-ci" / "reinstall"
marker = os.environ.get("GITHUB_RUN_ID", "local") + "-" + os.environ.get("GITHUB_RUN_ATTEMPT", "1")
config = Path(__file__).resolve().parents[1] / "tauri.conf.json"
version = "1.1.99" if sys.argv[2] == "1" else json.loads(config.read_text())["version"]
env = dict(os.environ, AGENTFORGE_SMOKE_REINSTALL="1", AGENTFORGE_SMOKE_VERSION=version)
subprocess.run([sys.argv[1], "--desktop-smoke"], env=env, check=True, timeout=180)
db = sqlite3.connect((profile / "agentforge.db").as_uri() + "?mode=rw", uri=True)
if sys.argv[2] == "1":
    db.execute("CREATE TABLE IF NOT EXISTS desktop_upgrade_marker (value TEXT)")
    db.execute("INSERT INTO desktop_upgrade_marker VALUES (?)", (marker,))
    db.commit()
else:
    assert db.execute("SELECT 1 FROM desktop_upgrade_marker WHERE value = ?", (marker,)).fetchone()
assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
db.close()
