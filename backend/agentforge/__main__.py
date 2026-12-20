"""Command line: `agentforge` runs the API server; `backup`, `restore` and `doctor` look after it.

Also available as `python -m agentforge`.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from agentforge import __version__, db_upgrade
from agentforge.config import Settings
from agentforge.db_config import check_database


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agentforge", description=__doc__)
    parser.add_argument("--version", action="version", version=f"AgentForge {__version__}")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("serve", help="run the API server (the default)")
    commands.add_parser("backup", help="save a copy of the database to <data dir>/backups")
    restore = commands.add_parser("restore", help="replace the database with a backup")
    restore.add_argument("file", type=Path)
    commands.add_parser("doctor", help="check that the configuration and database are usable")
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    try:
        if args.command == "backup":
            _require_sqlite(settings, "backup")
            print(f"Backup saved to {db_upgrade.backup(settings.db_path)}")
        elif args.command == "doctor":
            return _doctor(settings)
        elif args.command == "restore":
            _require_sqlite(settings, "restore")
            saved = db_upgrade.restore(settings.db_path, args.file)
            print(f"Restored {settings.db_path} from {args.file}")
            if saved:
                print(f"The database it replaced was saved to {saved}")
        else:
            database = check_database(settings)
            if not database.ok:
                print(f"error: {database.summary}", file=sys.stderr)
                return 1
            import uvicorn

            uvicorn.run(
                "agentforge.app:create_app", factory=True, host=settings.host, port=settings.port
            )
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


def _require_sqlite(settings: Settings, command: str) -> None:
    if settings.database_url.strip():
        raise ValueError(
            f"`agentforge {command}` works on the embedded SQLite file. With "
            "AGENTFORGE_DATABASE_URL set, use pg_dump and pg_restore for the PostgreSQL database."
        )


def _doctor(settings: Settings) -> int:
    """Run every check and print one line each. More checks are added over time (#6)."""
    checks = [("Database", check_database(settings))]
    for name, result in checks:
        print(f"[{'ok' if result.ok else 'FAIL'}] {name}: {result.summary}")
        for line in result.details:
            print(f"       {line}")
    return 0 if all(result.ok for _, result in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
