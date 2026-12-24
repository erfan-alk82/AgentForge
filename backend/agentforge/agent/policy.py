"""A project's allow and deny rules for commands, and what the audit log keeps (ADR 0034)."""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from agentforge.models import CommandRule

MAX_DETAIL_CHARS = 2000

# -- rules -------------------------------------------------------------------

# Programs and subcommands that usually go over the network. Without a sandbox (#19) this is
# a best guess from the command line.
_NETWORK = re.compile(
    r"""
      ://
    | ^(curl|wget|ssh|scp|sftp|rsync|nc|ncat|telnet|ftp|ping|nslookup|dig|gh|docker)\b
    | ^(iwr|irm|invoke-webrequest|invoke-restmethod|npx)\b
    | ^git\s+(push|pull|fetch|clone|ls-remote|submodule)\b
    | ^(pip3?|npm|pnpm|yarn|uv|poetry|cargo|go|gem|apt|apt-get|brew|choco|winget)
      \s+(install|i|add|ci|sync|update|upgrade|get|download|publish|pip)\b
    | ^(python3?|py)\s+-m\s+pip\b
    """,
    re.IGNORECASE | re.VERBOSE,
)
# Where one command of a line ends and the next starts, roughly.
_BREAKS = re.compile(r"[;&|\n(){}`]|\$\(")


def glob_match(pattern: str, text: str) -> bool:
    """Match `text` against a pattern where only `*` is special. Cannot backtrack."""
    first, *rest = pattern.split("*")
    if not rest:
        return text == pattern
    *middle, last = rest
    if len(text) < len(first) + len(last):
        return False
    if not text.startswith(first) or not text.endswith(last):
        return False
    position, end = len(first), len(text) - len(last)
    for chunk in middle:
        found = text.find(chunk, position, end)
        if found < 0:
            return False
        position = found + len(chunk)
    return True


def uses_network(text: str) -> bool:
    return bool(_NETWORK.search(text))


def _plain(text: str) -> str:
    """One command without quoting, and with its program named without folder or extension."""
    words = text.replace('"', "").replace("'", "").split()
    while words and re.match(r"\w+=", words[0]):
        words = words[1:]
    if not words:
        return ""
    name = re.split(r"[\\/]", words[0])[-1]
    words[0] = re.sub(r"\.(exe|cmd)$", "", name, flags=re.IGNORECASE)
    return " ".join(words)


def _in_folder(pattern: str, folder: str) -> bool:
    return glob_match(pattern.replace("\\", "/").casefold(), folder.casefold())


def denied_by(
    rules: Iterable[CommandRule],
    command: str,
    segments: Sequence[str],
    folders: Sequence[str],
) -> CommandRule | None:
    """The first deny rule that matches the line, or any command in it."""
    pieces = [" ".join(command.split()), *segments, *_BREAKS.split(command)]
    texts = dict.fromkeys(t for p in pieces for t in (" ".join(p.split()), _plain(p)) if t)
    for rule in rules:
        if rule.effect != "deny":
            continue
        if rule.directory and not any(_in_folder(rule.directory, f) for f in folders):
            continue
        for text in texts:
            if rule.network and not uses_network(text):
                continue
            if glob_match(rule.pattern.casefold(), text.casefold()):
                return rule
    return None


def allowed_by(rules: Iterable[CommandRule], needs: Sequence[str], folders: Sequence[str]) -> bool:
    """Whether every command that needs a person is covered by an allow rule."""
    allows = [
        rule
        for rule in rules
        if rule.effect == "allow"
        and (not rule.directory or all(_in_folder(rule.directory, f) for f in folders))
    ]
    return bool(needs) and all(
        any(
            (not rule.network or uses_network(text)) and glob_match(rule.pattern, text)
            for rule in allows
        )
        for text in needs
    )


# -- the audit log -----------------------------------------------------------

_HIDDEN = "[redacted]"
_SECRET_NAME = r"(?:token|secret|passw(?:or)?d|passwd|pwd|api[_-]?key|access[_-]?key|credential)"
# Each pattern keeps its first group and hides what follows. All run in linear time.
_SECRETS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"(-----BEGIN [A-Z ]*PRIVATE KEY-----)[^-]*(?:-----END [A-Z ]*PRIVATE KEY-----)?",
        r"(\b)(?:sk|rk)-[A-Za-z0-9_-]{16,}",
        r"(\b)(?:gh[pousr]_|github_pat_|xox[abprs]-|glpat-)[A-Za-z0-9_-]{10,}",
        r"(\b)(?:AKIA|ASIA)[0-9A-Z]{16}\b",
        r"(\b)AIza[0-9A-Za-z_-]{30,}",
        r"(\b)eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+",
        r"(\b(?:bearer|basic)\s+)[A-Za-z0-9._~+/=-]{8,}",
        r"(\bauthorization\s*[:=]\s*)[^\s'\"]+",
        r"(://)[^/\s:@'\"]*:[^/\s@'\"]+(?=@)",
        # NAME=value, --name value, "name": "value" and $env:NAME = 'value'
        rf"({_SECRET_NAME}[\w-]{{0,40}}[\"']?(?:\s*[=:]\s*|\s+)[\"']?)[^\s'\"&;|,}}]+",
    )
)


def redact(text: str) -> str:
    for pattern in _SECRETS:
        text = pattern.sub(lambda m: m.group(1) + _HIDDEN, text)
    return text


def describe(name: str, arguments: dict[str, Any]) -> str:
    """What an action is about, without file contents or secrets."""
    if name == "run_command":
        text = str(arguments.get("command", ""))
    elif name in ("write_file", "edit_file"):
        text = str(arguments.get("path", ""))
    else:
        short = {k: v[:200] if isinstance(v, str) else v for k, v in arguments.items()}
        text = json.dumps(short, ensure_ascii=False, default=str)
    return redact(text)[:MAX_DETAIL_CHARS]


@dataclass
class ActionRecord:
    """One action an agent asked for, filled in while it is carried out."""

    action: str
    detail: str
    agent: str = ""
    # auto, rule, approved, rejected, denied, or "" when it never got that far.
    decision: str = ""
    approved_by: str = ""
    # ok, error, timeout, "exit N", not_run or cancelled.
    outcome: str = "not_run"
    duration_ms: int = 0


@dataclass(frozen=True)
class Oversight:
    """What a run's agents answer to: the project's rules and its audit log."""

    rules: Callable[[], Awaitable[list[CommandRule]]]
    record: Callable[[ActionRecord], Awaitable[None]]


def outcome_of(action: str, ok: bool, output: str) -> str:
    if not ok:
        return "error"
    if action == "run_command":
        if output.startswith("Command timed out"):
            return "timeout"
        found = re.match(r"Exit code: (-?\d+)", output)
        if found and found.group(1) != "0":
            return f"exit {found.group(1)}"
    return "ok"
