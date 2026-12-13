"""How long the pre-send token estimate takes (issue #15's Rust question).

Usage (from backend/):
    uv run python benchmarks/bench_estimate.py [--repeat 200]

Builds requests like an agent's (system prompt, tool definitions, a growing
conversation with tool calls and file contents) at several sizes and reports the
median time of `estimate_tokens`. Network round trips to a model take 100s of ms,
so an estimate far below 1 ms needs no tokenizer and no Rust.
"""

from __future__ import annotations

import argparse
import platform
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agentforge.agent.tools import TOOLS  # noqa: E402
from agentforge.budgets import estimate_tokens  # noqa: E402
from agentforge.providers.base import Message, ToolCall, ToolSpec  # noqa: E402

SIZES = (10_000, 50_000, 200_000, 1_000_000)  # characters of conversation
CHUNK = "def handler(request):\n    return {'ok': True, 'items': [1, 2, 3]}  # sample\n"


def request(chars: int) -> tuple[list[Message], list[ToolSpec]]:
    messages = [Message(role="system", content="You are AgentForge. " * 100)]
    while sum(len(m.content) for m in messages) < chars:
        call = ToolCall(str(len(messages)), "read_file", {"path": f"src/m{len(messages)}.py"})
        messages.append(Message(role="assistant", tool_calls=(call,)))
        messages.append(Message(role="tool", content=CHUNK * 60, tool_call_id=call.id))
    tools = [ToolSpec(t.name, t.description, t.parameters) for t in TOOLS]
    return messages, tools


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=200)
    args = parser.parse_args()
    print(f"{platform.platform()} · Python {platform.python_version()}\n")
    print("| request size | estimated tokens | median time |")
    print("|---|---:|---:|")
    for size in SIZES:
        messages, tools = request(size)
        times = []
        for _ in range(args.repeat):
            start = time.perf_counter()
            tokens = estimate_tokens(messages, tools)
            times.append(time.perf_counter() - start)
        print(f"| {size:,} chars | {tokens:,} | {statistics.median(times) * 1000:.3f} ms |")


if __name__ == "__main__":
    main()
