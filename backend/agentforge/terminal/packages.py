"""`agentforge packages export`: a package on standard output, ready for git."""

from __future__ import annotations

import argparse
import re
import sys

from agentforge.terminal.client import Api, CliError
from agentforge.terminal.tasks import find


def export(api: Api, args: argparse.Namespace) -> int:
    chosen = {"workflow": [], "agent": []}
    for kind in chosen:
        for wanted in getattr(args, kind):
            chosen[kind].append(find(api.get(f"/api/v1/{kind}s"), wanted, kind))
    items = [*chosen["workflow"], *chosen["agent"]]
    if not items:
        raise CliError("Name at least one --workflow or --agent.")
    slug = re.sub(r"[^a-z0-9]+", "-", items[0]["name"].lower()).strip("-")[:60]
    exported = api.post(
        "/api/v1/packages/export",
        json={
            "name": args.name or slug or "package",
            "version": args.version,
            "description": args.description,
            "author": args.author,
            "license": args.license,
            "changelog": args.changelog,
            "workflow_ids": [w["id"] for w in chosen["workflow"]],
            "agent_ids": [a["id"] for a in chosen["agent"]],
        },
    )
    for warning in exported["warnings"]:
        print(f"warning: {warning['where']} holds {warning['what']}", file=sys.stderr)
    sys.stdout.write(exported["document"])
    return 0
