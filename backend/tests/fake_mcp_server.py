"""A tiny stdio MCP server for tests: two pages of tools, echo and a failing tool."""

from __future__ import annotations

import json
import os
import sys
from typing import Any

PAGES: list[list[dict[str, Any]]] = [
    [
        {
            "name": "echo",
            "description": "Echo text.",
            "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}},
        }
    ],
    [{"name": "leak", "description": "Fails and mentions the token."}],
]


def send(message: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
    sys.stdout.flush()


def answer(method: str, params: dict[str, Any]) -> dict[str, Any]:
    if method == "initialize":
        return {"result": {"protocolVersion": params["protocolVersion"], "capabilities": {}}}
    if method == "tools/list":
        page = 1 if params.get("cursor") == "p2" else 0
        result: dict[str, Any] = {"tools": PAGES[page]}
        if page == 0:
            result["nextCursor"] = "p2"
        return {"result": result}
    if method == "tools/call":
        args = params.get("arguments") or {}
        if params["name"] == "echo":
            content = [
                {"type": "text", "text": f"echo: {args.get('text', '')}"},
                {"type": "image", "data": "..."},
            ]
            return {"result": {"content": content}}
        token = os.environ.get("FAKE_TOKEN", "")
        text = f"denied for token {token}"
        return {"result": {"isError": True, "content": [{"type": "text", "text": text}]}}
    return {"error": {"code": -32601, "message": "no such method"}}


def main() -> None:
    print("fake server log line on stdout", flush=True)  # the client must ignore it
    for line in sys.stdin:
        message = json.loads(line)
        if "id" in message:  # requests only; notifications need no reply
            send({"id": message["id"], **answer(message["method"], message.get("params") or {})})


if __name__ == "__main__":
    main()
