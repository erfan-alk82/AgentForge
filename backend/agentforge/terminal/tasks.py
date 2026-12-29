"""`run`, `runs` and `chat`."""

from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Any

from agentforge.terminal.client import Api, CliError, error_message
from agentforge.terminal.output import clean, one_line, print_json, table

POLL_S = 0.5
FINISHED = ("completed", "failed", "cancelled")
EXIT_OK, EXIT_FAILED, EXIT_WAITING, EXIT_CANCELLED = 0, 1, 3, 130
RUN_COLUMNS = ("id", "status", "mode", "created_at", "task")


def find(items: list[dict[str, Any]], reference: str, noun: str) -> dict[str, Any]:
    """One item by id or name. An ambiguous name is refused rather than guessed."""
    matches = [item for item in items if item.get("id") == reference]
    matches = matches or [
        item for item in items if str(item.get("name", "")).lower() == reference.lower()
    ]
    if len(matches) != 1:
        problem = "No" if not matches else "More than one"
        raise CliError(f"{problem} {noun} matches '{clean(reference)}'. Use its id.")
    return matches[0]


def _provider_id(api: Api, reference: str) -> str:
    providers = api.get("/api/v1/providers")
    if reference:
        return str(find(providers, reference, "provider")["id"])
    if not providers:
        raise CliError("No provider is set up. Add one with `agentforge providers add`.")
    return str(providers[0]["id"])


def _run_body(api: Api, args: argparse.Namespace) -> dict[str, Any]:
    body: dict[str, Any] = {"task": args.task, "provider_id": _provider_id(api, args.provider)}
    if args.team or args.workflow:
        body["mode"] = "team"
    if args.workflow:
        workflows = api.get("/api/v1/workflows")
        body["workflow_id"] = find(workflows, args.workflow, "workflow")["id"]
    if args.workspace:
        body["workspace"] = args.workspace
    if args.file:
        body["files"] = args.file
    if args.ask_everything:
        body["permissions"] = {"files": "ask", "commands": "ask", "github": "ask"}
    return body


def describe_event(event: dict[str, Any]) -> str:
    """One line for an event. Unknown types are shown by name, never refused."""
    data = event.get("data") or {}
    kind = str(event.get("type", ""))
    if kind == "assistant.message":
        return f"  {clean(data.get('text', ''))}"
    if kind == "tool.call":
        return f"> {one_line(data.get('tool'))} {one_line(json.dumps(data.get('arguments', {})))}"
    if kind == "tool.result":
        state = "rejected" if data.get("rejected") else "ok" if data.get("ok") else "error"
        return f"< {one_line(data.get('tool'))} [{state}] {one_line(data.get('output', ''))}"
    if kind == "plan.created":
        steps = data.get("steps", [])
        return f"plan: {len(steps)} steps\n" + "\n".join(
            f"  {i}. {one_line(s.get('title') or s.get('description') or s)}"
            for i, s in enumerate(steps, 1)
        )
    detail = data.get("error") or data.get("result") or data.get("message") or ""
    return f"- {clean(kind)} {one_line(detail)}".rstrip()


def show_approval(item: dict[str, Any]) -> None:
    """Everything the decision covers, in full."""
    print(f"\nApproval needed: {clean(item['tool'])}")
    if item.get("agent_name"):
        print(f"Agent: {clean(item['agent_name'])}")
    print(clean(json.dumps(item.get("arguments", {}), indent=2, ensure_ascii=False)))
    if item.get("preview"):
        print(clean(item["preview"]))
    for warning in item.get("warnings", []):
        print(f"warning: {clean(warning)}")


def ask_decision(item: dict[str, Any]) -> tuple[str, str | None]:
    show_approval(item)
    while True:
        answer = input("Approve? [y]es / [n]o / note (reject with a reason): ").strip()
        if answer.lower() in ("y", "yes"):
            return "approve", None
        if answer.lower() in ("n", "no"):
            return "reject", None
        if answer.lower() == "note":
            return "reject", input("Reason: ").strip() or None


def _decide_pending(api: Api, run_id: str, *, reject_all: bool) -> bool:
    """Answer this run's approvals. False when one is left for someone else to decide."""
    for item in api.get("/api/v1/approvals/inbox"):
        if item["run_id"] != run_id:
            continue
        if reject_all:
            decision, reason = "reject", "Rejected by --reject-approvals."
            show_approval(item)
        elif sys.stdin.isatty():
            decision, reason = ask_decision(item)
        else:
            show_approval(item)
            return False
        api.post(f"/api/v1/approvals/{item['id']}", json={"decision": decision, "reason": reason})
    return True


def follow(api: Api, run_id: str, *, as_json: bool, reject_all: bool) -> int:
    """Print a run's timeline until it ends, answering approvals on the way."""
    seen = 0
    while True:
        run = api.get(f"/api/v1/runs/{run_id}")
        for event in api.get(f"/api/v1/runs/{run_id}/events.json", params={"after": seen}):
            seen = max(seen, event["seq"])
            print(json.dumps(event) if as_json else describe_event(event), flush=True)
        status = run["status"]
        if status in FINISHED:
            break
        if status == "awaiting_approval" and not _decide_pending(
            api, run_id, reject_all=reject_all
        ):
            print(
                f"Run {run_id} is waiting for an approval. Decide it in the web UI, or with "
                f"`agentforge runs show {run_id}` on a terminal.",
                file=sys.stderr,
            )
            return EXIT_WAITING
        time.sleep(POLL_S)
    if as_json:
        print(json.dumps({"run": run}))
    else:
        print(f"\n{status}: {clean(run.get('result') or run.get('error') or '')}".rstrip(": "))
    return {"completed": EXIT_OK, "cancelled": EXIT_CANCELLED}.get(status, EXIT_FAILED)


def run_task(api: Api, args: argparse.Namespace) -> int:
    run = api.post("/api/v1/runs", json=_run_body(api, args))
    if not args.json:
        print(f"Run {run['id']} in {clean(run['workspace'])}")
    try:
        return follow(api, run["id"], as_json=args.json, reject_all=args.reject_approvals)
    except KeyboardInterrupt:
        api.post(f"/api/v1/runs/{run['id']}/cancel")
        print("\nCancelled.", file=sys.stderr)
        return EXIT_CANCELLED


def runs(api: Api, args: argparse.Namespace) -> int:
    if args.action == "list":
        items = api.get("/api/v1/runs")
        print_json(items) if args.json else table(items, RUN_COLUMNS)
        return EXIT_OK
    if args.action == "show":
        return follow(api, args.id, as_json=args.json, reject_all=False)
    if args.action == "cancel":
        run = api.post(f"/api/v1/runs/{args.id}/cancel")
    elif args.action == "resume":
        body = {
            "scope": "failing" if args.failing_only else "all",
            "instruction": args.instruction,
            "accept_changes": args.accept_changes,
            "max_steps": args.max_steps,
            "provider_id": _provider_id(api, args.provider) if args.provider else None,
        }
        run = api.post(f"/api/v1/runs/{args.id}/resume", json=body)
        return follow(api, run["id"], as_json=args.json, reject_all=False)
    else:
        previous = api.get(f"/api/v1/runs/{args.id}")
        body = {
            "task": args.task,
            "provider_id": previous["provider_id"],
            "mode": previous["mode"],
            "parent_run_id": args.id,
        }
        run = api.post("/api/v1/runs", json=body)
        return follow(api, run["id"], as_json=args.json, reject_all=False)
    print_json(run) if args.json else print(f"Run {run['id']}: {run['status']}")
    return EXIT_OK


def send_message(api: Api, chat_id: str, content: str) -> None:
    """Stream one reply, printing it as it arrives."""
    url = f"/api/v1/chats/{chat_id}/messages/stream"
    with api.http.stream("POST", url, json={"content": content}) as response:
        if response.status_code >= 400:
            response.read()
            raise CliError(error_message(response))
        kind = ""
        for line in response.iter_lines():
            if line.startswith("event: "):
                kind = line[len("event: ") :]
            elif line.startswith("data: "):
                data = json.loads(line[len("data: ") :])
                if kind == "delta":
                    print(clean(data.get("text", "")), end="", flush=True)
                elif kind == "error":
                    raise CliError(clean(data.get("message", "The model failed.")))
    print()


def chat(api: Api, args: argparse.Namespace) -> int:
    session = api.post("/api/v1/chats", json={"provider_id": _provider_id(api, args.model)})
    if args.message:
        send_message(api, session["id"], args.message)
        return EXIT_OK
    print("Type a message. /exit or Ctrl+D ends the chat.")
    while True:
        try:
            content = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return EXIT_OK
        if content in ("/exit", "/quit"):
            return EXIT_OK
        if content:
            send_message(api, session["id"], content)
