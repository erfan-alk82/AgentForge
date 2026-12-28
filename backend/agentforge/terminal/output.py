"""What the terminal shows. Text from the server can hold anything a model or tool wrote."""

from __future__ import annotations

import json
import re
from typing import Any

# Escape sequences could repaint the screen and hide what an approval really does.
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
LINE_CHARS = 200


def clean(value: Any) -> str:
    """Printable text: control characters are shown as `\\xNN`, never sent to the terminal."""
    return _CONTROL.sub(lambda match: f"\\x{ord(match.group()):02x}", str(value))


def one_line(value: Any, limit: int = LINE_CHARS) -> str:
    text = " ".join(clean(value).split())
    return text if len(text) <= limit else f"{text[: limit - 1]}…"


def print_json(value: Any) -> None:
    print(json.dumps(value, indent=2))


def table(rows: list[dict[str, Any]], columns: tuple[str, ...]) -> None:
    if not rows:
        print("None.")
        return
    cells = [[one_line(row.get(column, ""), 60) for column in columns] for row in rows]
    widths = [
        max(len(column), *(len(row[index]) for row in cells))
        for index, column in enumerate(columns)
    ]
    for row in [[column.upper() for column in columns], *cells]:
        print(
            "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip()
        )
