"""The arguments of the API commands. argparse: already used, and adds no dependency."""

from __future__ import annotations

import argparse

from agentforge.config import Settings
from agentforge.terminal import packages, resources, tasks
from agentforge.terminal.client import connect

API_COMMANDS = ("run", "runs", "chat", "settings", "packages", *resources.RESOURCES)


def _connection_options() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--server", default="", help="default: AGENTFORGE_SERVER, else this machine"
    )
    common.add_argument("--local", action="store_true", help="start a server just for this command")
    common.add_argument("--insecure", action="store_true", help="allow plain http to another host")
    common.add_argument("--project", default="", help="project id (header)")
    common.add_argument("--user", default="", help="sign in as this user; the password is asked")
    common.add_argument("--json", action="store_true", help="print JSON")
    return common


def register(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    common = _connection_options()

    def add(parent, name: str, help_text: str) -> argparse.ArgumentParser:  # type: ignore[no-untyped-def]
        return parent.add_parser(name, help=help_text, parents=[common])

    run = add(commands, "run", "start a task and follow it")
    run.add_argument("task")
    run.add_argument("--provider", default="", help="provider name or id; default: the first")
    group = run.add_mutually_exclusive_group()
    group.add_argument("--team", action="store_true", help="planner, executor and reviewer")
    group.add_argument("--workflow", default="", help="workflow name or id")
    run.add_argument("--workspace", default="", help="absolute folder; default workspace if unset")
    run.add_argument("--file", action="append", default=[], help="workspace file; repeatable")
    run.add_argument("--ask-everything", action="store_true", help="ask before every action")
    run.add_argument(
        "--reject-approvals", action="store_true", help="reject instead of asking (for CI)"
    )

    runs = commands.add_parser("runs", help="list, show, cancel, resume or continue tasks")
    actions = runs.add_subparsers(dest="action", required=True)
    add(actions, "list", "recent tasks")
    add(actions, "show", "a task's timeline").add_argument("id")
    add(actions, "cancel", "stop a task").add_argument("id")
    resume = add(actions, "resume", "continue a failed or cancelled team task")
    resume.add_argument("id")
    resume.add_argument("--provider", default="", help="continue with this provider (name or id)")
    resume.add_argument(
        "--failing-only", action="store_true", help="only the stopped agent gets the changes"
    )
    resume.add_argument("--max-steps", type=int, help="new step limit")
    resume.add_argument("--instruction", default="", help="extra instruction for the agents")
    resume.add_argument(
        "--accept-changes", action="store_true", help="continue although files changed"
    )
    follow_up = add(actions, "continue", "follow up on a finished task")
    follow_up.add_argument("id")
    follow_up.add_argument("task")

    chat = add(commands, "chat", "chat with a model")
    chat.add_argument("--model", default="", help="provider name or id; default: the first")
    chat.add_argument("--message", default="", help="send one message and exit")

    package = commands.add_parser("packages", help="share agents and workflows")
    actions = package.add_subparsers(dest="action", required=True)
    export = add(actions, "export", "write a package to standard output")
    export.add_argument("--workflow", action="append", default=[], help="name or id; repeatable")
    export.add_argument("--agent", action="append", default=[], help="name or id; repeatable")
    export.add_argument("--name", default="", help="package name; default: from the first item")
    export.add_argument("--version", default="1.0.0")
    export.add_argument("--description", default="")
    export.add_argument("--author", default="")
    export.add_argument("--license", default="")
    export.add_argument("--changelog", default="", help="notes for this version")

    for name, resource in resources.RESOURCES.items():
        group_parser = commands.add_parser(name, help=f"manage {name}")
        actions = group_parser.add_subparsers(dest="action", required=True)
        add(actions, "list", f"list {name}")
        for action in ("add", "edit", "remove"):
            sub = add(actions, action, f"{action} a {resource.noun}")
            if action != "add":
                sub.add_argument("id", help="id or name")
            if action == "remove":
                sub.add_argument("--yes", action="store_true", help="don't ask")
                continue
            sub.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
            sub.add_argument("--from-file", default="", help="a JSON object; - reads stdin")
            if name == "providers":
                key = sub.add_mutually_exclusive_group()
                key.add_argument("--api-key-env", default="", help="variable holding the key")
                key.add_argument("--ask-api-key", action="store_true", help="type the key")

    settings = commands.add_parser("settings", help="project settings")
    areas = settings.add_subparsers(dest="action", required=True)
    allowed = add(areas, "permissions", "what agents may do without asking")
    for field in ("files", "commands", "github"):
        allowed.add_argument(f"--{field}", choices=("ask", "auto", "off"))


def dispatch(args: argparse.Namespace, settings: Settings) -> int:
    handlers = {
        "run": tasks.run_task,
        "runs": tasks.runs,
        "chat": tasks.chat,
        "packages": packages.export,
        "settings": resources.permissions,
        **dict.fromkeys(resources.RESOURCES, resources.manage),
    }
    with connect(
        settings,
        server=args.server,
        local=args.local,
        insecure=args.insecure,
        project=args.project,
        user=args.user,
    ) as api:
        return handlers[args.command](api, args)
