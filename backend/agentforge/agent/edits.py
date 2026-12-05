"""Pure text-edit and diff helpers for file tools (no I/O)."""

from __future__ import annotations

import difflib

from agentforge.agent.errors import WorkspaceError

MAX_DIFF_LINES = 400
DIFF_CONTEXT_LINES = 3


def apply_edit(text: str, old: str, new: str) -> str:
    """Replace exactly one occurrence of `old` with `new`.

    Models usually send LF line endings; when the file uses CRLF the edit is
    retried with CRLF so it still applies without changing the file's style.
    """
    if not old:
        raise WorkspaceError("old_text must not be empty. Use write_file to create files.")
    count = text.count(old)
    if count == 0 and "\r\n" in text and "\r\n" not in old:
        old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
        count = text.count(old)
    if count == 0:
        raise WorkspaceError(
            "old_text was not found in the file. Read the file again and copy the exact text."
        )
    if count > 1:
        raise WorkspaceError(
            f"old_text matches {count} places. Include more surrounding lines to make it unique."
        )
    return text.replace(old, new, 1)


def unified_diff(path: str, before: str, after: str) -> str:
    """A bounded unified diff suitable for showing in an approval prompt."""
    lines = list(
        difflib.unified_diff(
            before.splitlines(),
            after.splitlines(),
            fromfile=f"a/{path}",
            tofile=f"b/{path}",
            n=DIFF_CONTEXT_LINES,
            lineterm="",
        )
    )
    if len(lines) > MAX_DIFF_LINES:
        omitted = len(lines) - MAX_DIFF_LINES
        lines = [*lines[:MAX_DIFF_LINES], f"… {omitted} more diff lines"]
    return "\n".join(lines)
