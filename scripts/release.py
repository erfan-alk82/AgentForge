#!/usr/bin/env python3
"""Work out the next version from the commits since the last tag, and prepare it.

    python scripts/release.py next      # print the next version, or nothing if none is due
    python scripts/release.py prepare   # write that version and its changelog section

Commits follow Conventional Commits: `fix:` and `perf:` raise the patch number, `feat:` the
minor one, and `!` after the type or a `BREAKING CHANGE:` footer the major one. Other types
release nothing by themselves. `.github/workflows/version.yml` runs this on `main`.
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Iterable
from datetime import UTC, date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_version import problems, versions  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
UNRELEASED = "## [Unreleased]"
LEVELS = {"fix": 1, "perf": 1, "feat": 2}
MAJOR = 3
_SUBJECT = re.compile(r"^(?P<type>[a-z]+)(?:\([^)]*\))?(?P<breaking>!)?: (?P<text>.+)")
_FOOTER = re.compile(r"^BREAKING[ -]CHANGE: ", re.MULTILINE)
_NUMBER = r'"\d+\.\d+\.\d+"'
# Each file with the text in front of the version it declares, and how often that occurs.
VERSION_FILES = (
    ("backend/pyproject.toml", r"^version = ", 1),
    ("backend/agentforge/__init__.py", r"^__version__ = ", 1),
    ("backend/uv.lock", r'^name = "agentforge(?:-core)?"\nversion = ', 2),
    ("frontend/package.json", r'^  "version": ', 1),
    ("frontend/package-lock.json", r'^ +"name": "agentforge-frontend",\n +"version": ', 2),
    ("rust/agentforge-core/Cargo.toml", r"^version = ", 1),
    ("rust/agentforge-core/Cargo.lock", r'^name = "agentforge-core"\nversion = ', 1),
    ("rust/agentforge-core/pyproject.toml", r"^version = ", 1),
)


class ReleaseError(Exception):
    """The repository is not in the state this script expects."""


def level(message: str) -> int:
    """How much one commit raises the version: 0 not at all, 1 patch, 2 minor, 3 major."""
    match = _SUBJECT.match(message)
    if _FOOTER.search(message) or (match and match["breaking"]):
        return MAJOR
    return LEVELS.get(match["type"], 0) if match else 0


def next_version(current: str, messages: Iterable[str]) -> str | None:
    """The version these commits lead to; None when nothing in them is released."""
    highest = max((level(message) for message in messages), default=0)
    if not highest:
        return None
    major, minor, patch = (int(part) for part in current.split("."))
    if highest == MAJOR:
        return f"{major + 1}.0.0"
    return f"{major}.{minor + 1}.0" if highest == LEVELS["feat"] else f"{major}.{minor}.{patch + 1}"


def notes_from(messages: Iterable[str]) -> str:
    """Changelog lines from commit subjects, for when nobody wrote any."""
    groups: dict[str, list[str]] = {"Breaking": [], "Added": [], "Fixed": []}
    for message in messages:
        rise, match = level(message), _SUBJECT.match(message)
        if rise and match:
            heading = "Breaking" if rise == MAJOR else "Added" if rise == 2 else "Fixed"
            groups[heading].append(f"- {match['text'][0].upper()}{match['text'][1:]}")
    return "\n\n".join(
        f"### {name}\n\n" + "\n".join(lines) for name, lines in groups.items() if lines
    )


def release_changelog(text: str, version: str, day: date, fallback: str) -> str:
    """Turn the unreleased section into this version's, with an empty one above it."""
    if text.count(UNRELEASED + "\n") != 1:
        raise ReleaseError(f"CHANGELOG.md needs exactly one '{UNRELEASED}' heading.")
    before, after = text.split(UNRELEASED + "\n")
    written, heading, older = after.partition("\n## [")
    section = f"## [{version}] - {day.isoformat()}\n\n{written.strip() or fallback}\n"
    return f"{before}{UNRELEASED}\n\n{section}{heading}{older}"


def set_version(root: Path, version: str) -> None:
    updated = {}
    for name, prefix, expected in VERSION_FILES:
        text = (root / name).read_text(encoding="utf-8")
        text, found = re.subn(
            f"({prefix}){_NUMBER}", rf'\g<1>"{version}"', text, flags=re.MULTILINE
        )
        if found != expected:
            raise ReleaseError(f"{name}: found {found} version(s) to change, expected {expected}.")
        updated[name] = text
    for name, text in updated.items():
        (root / name).write_text(text, encoding="utf-8", newline="\n")


def _git(*args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True
    )
    return done.stdout


def _current() -> str:
    found = versions()
    wrong = problems(found, None)
    if wrong:
        raise ReleaseError("; ".join(wrong))
    return next(iter(found.values()))


def _commits_since(version: str) -> list[str] | None:
    """Commit messages since that version's tag, oldest first. None: it has no tag yet."""
    tag = f"v{version}"
    if not _git("tag", "--list", tag).strip():
        return None
    log = _git("log", "--no-merges", "--reverse", "--format=%B%x00", f"{tag}..HEAD")
    return [message.strip() for message in log.split("\0") if message.strip()]


def main(argv: list[str]) -> int:
    if argv not in (["next"], ["prepare"]):
        print(__doc__, file=sys.stderr)
        return 2
    try:
        current = _current()
        messages = _commits_since(current)
        if messages is None:
            print(f"v{current} is not tagged yet; no next version until it is.", file=sys.stderr)
            return 0
        version = next_version(current, messages)
        if version is None:
            print(f"Nothing to release since v{current}.", file=sys.stderr)
            return 0
        if argv == ["prepare"]:
            changelog = ROOT / "CHANGELOG.md"
            text = release_changelog(
                changelog.read_text(encoding="utf-8"),
                version,
                datetime.now(UTC).date(),
                notes_from(messages),
            )
            set_version(ROOT, version)
            changelog.write_text(text, encoding="utf-8", newline="\n")
    except ReleaseError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(version)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
