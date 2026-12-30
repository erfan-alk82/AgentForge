"""Check the real packaged app and retain a marker between two installs."""
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

profile = Path(tempfile.gettempdir()) / "agentforge-desktop-ci" / "reinstall"
env = dict(os.environ, AGENTFORGE_SMOKE_REINSTALL="1")
subprocess.run([sys.argv[1], "--desktop-smoke"], env=env, check=True, timeout=180)
db = sqlite3.connect((profile / "agentforge.db").as_uri() + "?mode=rw", uri=True)
if sys.argv[2] == "1":
    db.execute("CREATE TABLE IF NOT EXISTS desktop_upgrade_marker (value INTEGER)")
    db.execute("INSERT INTO desktop_upgrade_marker VALUES (5)")
    db.commit()
else:
    assert db.execute("SELECT value FROM desktop_upgrade_marker").fetchone() == (5,)
assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
db.close()
