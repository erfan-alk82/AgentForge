"""Run with Python 3.12 and uv on the packaging host."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parent
runtime = root / "payload/runtime"
backend = root.parent / "backend"
uv = shutil.which("uv")
if not uv:
    raise SystemExit("Install uv first")
if runtime.exists():
    raise SystemExit("Use a clean checkout or move the old payload/runtime aside")

with tempfile.TemporaryDirectory() as work:
    cache = Path(work)
    if len(sys.argv) > 1:
        source = Path(sys.argv[1]).resolve()
    else:
        subprocess.run([uv, "python", "install", "3.12", "--no-bin",
                        "--install-dir", cache], check=True)
        source = next(p for p in cache.glob("cpython-3.12.*") if p.is_dir())
    shutil.copytree(source, runtime, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    python = runtime / ("python.exe" if os.name == "nt" else "bin/python3")
    req = cache / "requirements.txt"
    subprocess.run([uv, "export", "--python", python, "--project", backend, "--locked", "--no-dev",
                    "--no-emit-project", "--output-file", req],
                   check=True, stdout=subprocess.DEVNULL)
    site = Path(subprocess.check_output([python, "-I", "-c",
        "import sysconfig;print(sysconfig.get_path('purelib'))"], text=True).strip())
    if not site.resolve().is_relative_to(runtime):
        raise RuntimeError("Python runtime is not relocatable")
    # uv-managed CPython is externally managed. Populate only the staged
    # distribution, without changing the build host or its PEP 668 policy.
    subprocess.run([uv, "pip", "install", "--python", python, "--target", site,
                    "--link-mode", "copy", "--require-hashes", "-r", req], check=True)
    shutil.copytree(backend / "agentforge", site / "agentforge",
                    ignore=shutil.ignore_patterns("__pycache__"))
    subprocess.run([python, "-I", "-B", "-c",
        "import agentforge.app, projectmem.cli, uvicorn, sqlite3"], check=True)
