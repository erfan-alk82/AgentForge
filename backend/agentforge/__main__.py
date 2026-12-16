"""Command line: `agentforge` runs the API server; `agentforge backup|restore` manage data.

Also available as `python -m agentforge`.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from agentforge import __version__, db_upgrade
from agentforge.config import Settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agentforge", description=__doc__)
    parser.add_argument("--version", action="version", version=f"AgentForge {__version__}")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("serve", help="run the API server (the default)")
    commands.add_parser("backup", help="save a copy of the database to <data dir>/backups")
    restore = commands.add_parser("restore", help="replace the database with a backup")
    restore.add_argument("file", type=Path)
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    try:
        if args.command == "backup":
            print(f"Backup saved to {db_upgrade.backup(settings.db_path)}")
        elif args.command == "restore":
            saved = db_upgrade.restore(settings.db_path, args.file)
            print(f"Restored {settings.db_path} from {args.file}")
            if saved:
                print(f"The database it replaced was saved to {saved}")
        else:
            import uvicorn

            uvicorn.run(
                "agentforge.app:create_app", factory=True, host=settings.host, port=settings.port
            )
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
