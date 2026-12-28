"""The HTTP API contract (#24): a snapshot of the released API and what would break it.

`docs/api/openapi-v1.json` is the API as last released. A test fails when the current code takes
something away from it. Refresh it at a release with `python -m agentforge.api_contract`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SNAPSHOT = Path(__file__).resolve().parents[2] / "docs" / "api" / "openapi-v1.json"
# Prose changes often and breaks nothing.
_PROSE = ("description", "summary", "title")
_METHODS = ("get", "put", "post", "delete", "patch")


def _strip(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _strip(item)
            for key, item in value.items()
            # A *field* called "title" is a schema (a dict); only prose strings go.
            if not (key in _PROSE and isinstance(item, str))
        }
    if isinstance(value, list):
        return [_strip(item) for item in value]
    return value


def current_schema() -> dict[str, Any]:
    from agentforge.app import create_app
    from agentforge.config import Settings

    return _strip(create_app(Settings()).openapi())


def _resolve(schema: dict[str, Any], node: dict[str, Any]) -> dict[str, Any]:
    ref = node.get("$ref")
    return schema["components"]["schemas"][ref.rsplit("/", 1)[1]] if ref else node


def _kind(schema: dict[str, Any], node: dict[str, Any]) -> str:
    node = _resolve(schema, node)
    if "anyOf" in node:
        return "|".join(sorted({_kind(schema, option) for option in node["anyOf"]}))
    return str(node.get("type", "object"))


def _fields(
    schema: dict[str, Any],
    node: dict[str, Any],
    prefix: str = "",
    seen: frozenset[str] = frozenset(),
) -> dict[str, tuple[str, bool]]:
    """Every field reachable in a body: dotted name -> (type, required)."""
    ref = node.get("$ref", "")
    if ref in seen and ref:
        return {}
    seen = seen | {ref}
    node = _resolve(schema, node)
    found: dict[str, tuple[str, bool]] = {}
    for option in node.get("anyOf", []):
        found.update(_fields(schema, option, prefix, seen))
    if "items" in node:
        found.update(_fields(schema, node["items"], f"{prefix}[]", seen))
    required = set(node.get("required", []))
    for name, child in node.get("properties", {}).items():
        path = f"{prefix}.{name}" if prefix else name
        found[path] = (_kind(schema, child), name in required)
        found.update(_fields(schema, child, path, seen))
    return found


def _body(schema: dict[str, Any], holder: dict[str, Any]) -> dict[str, tuple[str, bool]]:
    content = holder.get("content", {}).get("application/json", {})
    return _fields(schema, content.get("schema", {}))


def _operation_changes(
    old: dict[str, Any], new: dict[str, Any], before: dict[str, Any], after: dict[str, Any]
) -> list[str]:
    problems: list[str] = []
    old_params = {(p["name"], p["in"]): p for p in before.get("parameters", [])}
    new_params = {(p["name"], p["in"]): p for p in after.get("parameters", [])}
    problems += [f"parameter {name} removed" for name, _ in old_params.keys() - new_params.keys()]
    for key, param in new_params.items():
        if param.get("required") and not old_params.get(key, {}).get("required"):
            problems.append(f"parameter {key[0]} became required")

    sent_before = _body(old, before.get("requestBody", {}))
    sent_after = _body(new, after.get("requestBody", {}))
    problems += [f"request field {name} removed" for name in sent_before.keys() - sent_after.keys()]
    for name, (kind, required) in sent_after.items():
        previous = sent_before.get(name)
        parent = name.rpartition(".")[0]
        # A required field inside a new optional object asks nothing of old clients.
        if (
            required
            and (previous is None or not previous[1])
            and (not parent or parent in sent_before)
        ):
            problems.append(f"request field {name} became required")
        if previous and not set(previous[0].split("|")) <= set(kind.split("|")):
            problems.append(f"request field {name} no longer takes {previous[0]}")

    for status, response in before.get("responses", {}).items():
        if not status.startswith("2"):
            continue
        answer = after.get("responses", {}).get(status)
        if answer is None:
            problems.append(f"success status {status} removed")
            continue
        got_before, got_after = _body(old, response), _body(new, answer)
        problems += [
            f"response field {name} removed" for name in got_before.keys() - got_after.keys()
        ]
        for name in got_before.keys() & got_after.keys():
            was, now = set(got_before[name][0].split("|")), set(got_after[name][0].split("|"))
            if not now <= was:
                problems.append(f"response field {name} can now be {'|'.join(sorted(now - was))}")
    return problems


def breaking_changes(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """What a client written against `old` would lose with `new`. Additions are not listed."""
    problems: list[str] = []
    for path, operations in old.get("paths", {}).items():
        for method, before in operations.items():
            if method not in _METHODS:
                continue
            where = f"{method.upper()} {path}"
            after = new.get("paths", {}).get(path, {}).get(method)
            if after is None:
                problems.append(f"{where}: removed")
                continue
            problems += [
                f"{where}: {problem}" for problem in _operation_changes(old, new, before, after)
            ]
    return sorted(problems)


def load_snapshot() -> dict[str, Any]:
    return json.loads(SNAPSHOT.read_text(encoding="utf-8"))


def write_snapshot() -> None:
    text = json.dumps(current_schema(), indent=1, sort_keys=True) + "\n"
    SNAPSHOT.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    write_snapshot()
    print(f"Wrote {SNAPSHOT}")
