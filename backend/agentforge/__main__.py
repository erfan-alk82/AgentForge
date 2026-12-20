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
from agentforge.migrate_data import migrate_to_postgres


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agentforge", description=__doc__)
    parser.add_argument("--version", action="version", version=f"AgentForge {__version__}")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("serve", help="run the API server (the default)")
    commands.add_parser("backup", help="save a copy of the database to <data dir>/backups")
    restore = commands.add_parser("restore", help="replace the database with a backup")
    restore.add_argument("file", type=Path)
    commands.add_parser("doctor", help="check that the configuration and database are usable")
    move = commands.add_parser(
        "migrate-to-postgres",
        help="copy the SQLite database into the PostgreSQL database in AGENTFORGE_DATABASE_URL",
    )
    move.add_argument("--dry-run", action="store_true", help="only report what would be copied")
    move.add_argument("--source", type=Path, help="the SQLite file (default: the data folder's)")
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    try:
        if args.command == "backup":
            _require_sqlite(settings, "backup")
            print(f"Backup saved to {db_upgrade.backup(settings.db_path)}")
        elif args.command == "doctor":
            return _doctor(settings)
        elif args.command == "migrate-to-postgres":
            return _migrate(settings, args.source, args.dry_run)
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
    # RuntimeError covers the database errors (unreachable, schema too new, copy refused).
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


def _require_sqlite(settings: Settings, command: str) -> None:
    if settings.database_url.strip():
        raise ValueError(
            f"`agentforge {command}` works on the embedded SQLite file. With "
            "AGENTFORGE_DATABASE_URL set, use pg_dump and pg_restore for the PostgreSQL database."
        )


def _migrate(settings: Settings, source: Path | None, dry_run: bool) -> int:
    if not settings.database_url.strip():
        raise ValueError(
            "Set AGENTFORGE_DATABASE_URL to the PostgreSQL database to copy into. "
            "See docs/guides/database.md."
        )
    report = migrate_to_postgres(
        source or settings.db_path,
        settings.database_url,
        dry_run=dry_run,
        progress=print,
    )
    for entry in report.tables:
        target = "no table yet" if entry.target_rows is None else f"{entry.target_rows} there now"
        suffix = f" ({target})" if dry_run else ""
        print(f"  {entry.table:<16}{entry.source_rows:>8} rows{suffix}")
    for note in report.notes:
        print(note)
    if report.already_done:
        print("The PostgreSQL database already holds this data. Nothing was changed.")
    elif dry_run:
        print(f"Dry run: {report.total_rows} rows would be copied. Nothing was changed.")
    else:
        print(f"Copied {report.total_rows} rows and checked every table's row count.")
        print("Start AgentForge with AGENTFORGE_DATABASE_URL set to use the new database.")
    return 0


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
