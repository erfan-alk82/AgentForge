"""`providers`, `agents`, `workflows`, `skills`, `workspaces` and `settings`."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agentforge.terminal.client import Api, CliError
from agentforge.terminal.output import print_json, table
from agentforge.terminal.tasks import find

SECRET_FIELDS = ("api_key", "token", "password")


@dataclass(frozen=True)
class Resource:
    noun: str
    path: str
    columns: tuple[str, ...]
    # The fields an edit sends back, so that unchanged ones are kept.
    fields: tuple[str, ...]
    edit_method: str = "PUT"


RESOURCES = {
    "providers": Resource(
        "provider",
        "/api/v1/providers",
        ("id", "name", "kind", "model", "has_api_key"),
        ("name", "kind", "base_url", "model", "limits", "fallback_provider_id", "capabilities"),
    ),
    "agents": Resource(
        "agent",
        "/api/v1/agents",
        ("id", "name", "role", "tier"),
        (
            "name",
            "role",
            "provider_id",
            "instructions",
            "tools",
            "max_steps",
            "description",
            "skills",
            "requirements",
            "params",
            "fallback_provider_ids",
            "tier",
        ),
    ),
    "workflows": Resource(
        "workflow",
        "/api/v1/workflows",
        ("id", "name", "is_default", "description"),
        ("name", "description", "nodes", "edges", "delegation"),
    ),
    "skills": Resource(
        "skill", "/api/v1/skills", ("id", "name", "description"), ("name", "description", "body")
    ),
    "workspaces": Resource(
        "workspace",
        "/api/v1/workspaces",
        ("id", "name", "path", "is_default"),
        ("name", "is_default"),
        "PATCH",
    ),
}


def parse_fields(pairs: list[str]) -> dict[str, Any]:
    """`key=value` pairs. A value that reads as JSON is sent as JSON."""
    fields: dict[str, Any] = {}
    for pair in pairs:
        key, separator, value = pair.partition("=")
        if not separator or not key:
            raise CliError(f"--set takes key=value, not '{pair}'.")
        if key in SECRET_FIELDS:
            raise CliError(
                f"Never put {key} on the command line. Use --api-key-env or --ask-api-key."
            )
        try:
            fields[key] = json.loads(value)
        except json.JSONDecodeError:
            fields[key] = value
    return fields


def _body(args: argparse.Namespace) -> dict[str, Any]:
    body: dict[str, Any] = {}
    if args.from_file:
        text = (
            sys.stdin.read()
            if args.from_file == "-"
            else Path(args.from_file).read_text(encoding="utf-8")
        )
        loaded = json.loads(text)
        if not isinstance(loaded, dict):
            raise CliError("--from-file holds one JSON object.")
        body.update(loaded)
    body.update(parse_fields(args.set))
    key_env = getattr(args, "api_key_env", "")
    if key_env:
        if not os.environ.get(key_env):
            raise CliError(f"The environment variable {key_env} is not set.")
        body["api_key"] = os.environ[key_env]
    elif getattr(args, "ask_api_key", False):
        body["api_key"] = getpass.getpass("API key: ")
    return body


def _editable(resource: Resource, item: dict[str, Any]) -> dict[str, Any]:
    # A provider is read with its own values as `overrides` and saved as `capabilities`.
    if resource.noun == "provider":
        item = {**item, "capabilities": item.get("overrides", {})}
    return {key: item[key] for key in resource.fields if key in item}


def manage(api: Api, args: argparse.Namespace) -> int:
    resource = RESOURCES[args.command]
    if args.action == "add":
        created = api.post(resource.path, json=_body(args))
        print_json(created) if args.json else print(f"Added {resource.noun} {created['id']}.")
        return 0
    items = api.get(resource.path)
    if args.action == "list":
        print_json(items) if args.json else table(items, resource.columns)
        return 0
    item = find(items, args.id, resource.noun)
    url = f"{resource.path}/{item['id']}"
    if args.action == "remove":
        if not args.yes:
            if not sys.stdin.isatty():
                raise CliError("Removing can't be undone. Add --yes to do it without a terminal.")
            if input(f"Remove {resource.noun} {item['id']}? [y/N] ").strip().lower() != "y":
                print("Nothing was removed.")
                return 0
        api.request("DELETE", url)
        print(f"Removed {resource.noun} {item['id']}.")
        return 0
    changes = _body(args)
    if not changes:
        raise CliError("Nothing to change. Use --set key=value or --from-file.")
    body = {**_editable(resource, item), **changes}
    updated = api.request(resource.edit_method, url, json=body)
    print_json(updated) if args.json else print(f"Updated {resource.noun} {updated['id']}.")
    return 0


def permissions(api: Api, args: argparse.Namespace) -> int:
    current = api.get("/api/v1/settings/permissions")
    changes = {
        key: value
        for key in ("files", "commands", "github")
        if (value := getattr(args, key)) is not None
    }
    if changes:
        current = api.request("PUT", "/api/v1/settings/permissions", json={**current, **changes})
    if args.json:
        print_json(current)
    else:
        for key, value in current.items():
            print(f"{key}: {value}")
    return 0
