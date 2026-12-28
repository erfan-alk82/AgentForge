"""Command line: `agentforge` runs the API server, looks after it, and uses its API.

Also available as `python -m agentforge`.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import platform
import sys
from pathlib import Path

from agentforge import __version__, db_upgrade, doctor
from agentforge.auth import TOKEN_FILE, AuthService, check_mode
from agentforge.config import Settings
from agentforge.db_config import check_database
from agentforge.errors import AppError
from agentforge.migrate_data import migrate_to_postgres
from agentforge.runner_client import check_server, run_runner
from agentforge.storage import open_storage
from agentforge.terminal import parser as terminal


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agentforge", description=__doc__)
    parser.add_argument("--version", action="version", version=f"AgentForge {__version__}")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("serve", help="run the API server (the default)")
    commands.add_parser("backup", help="save a copy of the database to <data dir>/backups")
    restore = commands.add_parser("restore", help="replace the database with a backup")
    restore.add_argument("file", type=Path)
    check = commands.add_parser(
        "doctor", help="check the configuration, database, providers and GitHub connection"
    )
    check.add_argument("--json", action="store_true", help="print the results as JSON")
    check.add_argument(
        "--model-call",
        action="store_true",
        help="test each provider with a real (small, billable) model request",
    )
    move = commands.add_parser(
        "migrate-to-postgres",
        help="copy the SQLite database into the PostgreSQL database in AGENTFORGE_DATABASE_URL",
    )
    move.add_argument("--dry-run", action="store_true", help="only report what would be copied")
    move.add_argument("--source", type=Path, help="the SQLite file (default: the data folder's)")
    runner = commands.add_parser("runner", help="run your server tasks' tools on this computer")
    runner.add_argument("--server", required=True, help="the server's address, https://...")
    runner.add_argument("--folder", required=True, type=Path, help="the folder tasks work in")
    runner.add_argument("--name", default=platform.node() or "device")
    runner.add_argument("--project", default="", help="project name; default: your first")
    runner.add_argument("--no-commands", action="store_true", help="never run shell commands")
    runner.add_argument("--insecure", action="store_true", help="allow plain http to another host")
    users = commands.add_parser("users", help="manage who can sign in (AGENTFORGE_AUTH=users)")
    actions = users.add_subparsers(dest="action", required=True)
    add = actions.add_parser("add", help="create a user; the password is asked for")
    add.add_argument("name")
    add.add_argument("--admin", action="store_true", help="may manage users and server settings")
    actions.add_parser("list", help="list users")
    for action, text in (
        ("password", "set a user's password and end their sessions"),
        ("disable", "stop a user from signing in"),
        ("enable", "let a disabled user sign in again"),
    ):
        actions.add_parser(action, help=text).add_argument("name")
    terminal.register(commands)
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    try:
        if args.command == "backup":
            _require_sqlite(settings, "backup")
            print(f"Backup saved to {db_upgrade.backup(settings.db_path)}")
        elif args.command in terminal.API_COMMANDS:
            return terminal.dispatch(args, settings)
        elif args.command == "doctor":
            return _doctor(settings, as_json=args.json, model_call=args.model_call)
        elif args.command == "runner":
            server = check_server(args.server, insecure=args.insecure)
            return asyncio.run(
                run_runner(
                    server,
                    args.folder,
                    args.name,
                    args.project,
                    allow_commands=not args.no_commands,
                    settings=settings,
                )
            )
        elif args.command == "users":
            return asyncio.run(_users(settings, args))
        elif args.command == "migrate-to-postgres":
            return _migrate(settings, args.source, args.dry_run)
        elif args.command == "restore":
            _require_sqlite(settings, "restore")
            saved = db_upgrade.restore(settings.db_path, args.file)
            print(f"Restored {settings.db_path} from {args.file}")
            if saved:
                print(f"The database it replaced was saved to {saved}")
        else:
            check_mode(settings)
            database = check_database(settings)
            if not database.ok:
                print(f"error: {database.summary}", file=sys.stderr)
                return 1
            if settings.auth_mode == "local":
                print(f"API token for this launch: in {settings.data_dir / TOKEN_FILE}")
            import uvicorn

            uvicorn.run(
                "agentforge.app:create_app", factory=True, host=settings.host, port=settings.port
            )
    # RuntimeError covers the database errors (unreachable, schema too new, copy refused).
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, RuntimeError, AppError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


async def _users(settings: Settings, args: argparse.Namespace) -> int:
    storage = open_storage(settings)
    try:
        auth = AuthService(storage, settings)
        if args.action == "list":
            for user in await auth.list_users():
                flags = ["admin"] if user.is_admin else []
                flags += ["disabled"] if user.disabled else []
                print(f"{user.name}{'  (' + ', '.join(flags) + ')' if flags else ''}")
            return 0
        if args.action == "add":
            await auth.create_user(args.name, _new_password(), is_admin=args.admin)
            print(f"Created {args.name}.")
            return 0
        user = await storage.get_user_by_name(args.name)
        if user is None:
            raise ValueError(f"There is no user called {args.name}.")
        if args.action == "password":
            await auth.set_password(user.id, _new_password())
        else:
            await auth.set_disabled(user.id, args.action == "disable")
        print(f"Updated {user.name}.")
        return 0
    finally:
        storage.close()


def _new_password() -> str:
    """Asked twice on a terminal; one line from a pipe, so it never appears in a command."""
    if not sys.stdin.isatty():
        return sys.stdin.readline().rstrip("\r\n")
    first = getpass.getpass("Password: ")
    if first != getpass.getpass("Repeat it: "):
        raise ValueError("The passwords differ.")
    return first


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


def _doctor(settings: Settings, *, as_json: bool, model_call: bool) -> int:
    checks = asyncio.run(doctor.run_checks(settings, model_call=model_call))
    if as_json:
        print(json.dumps(doctor.as_json(checks), indent=2))
    else:
        print(doctor.render_text(checks))
    return 0 if doctor.passed(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
