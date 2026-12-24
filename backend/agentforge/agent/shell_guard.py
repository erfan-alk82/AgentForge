"""Reads a shell command well enough to say whether auto mode may run it (ADR 0030).

Commands get the protections file tools have: stay inside the workspace, leave protected
folders alone, and follow the file-change setting and recorded decisions. A shell has
endless spellings, so this works the other way round from a block list: a command runs
without asking only when every part of it is understood. Anything else asks.

This is a safety net, not a sandbox: a test or script runs whatever code it contains.
"""

from __future__ import annotations

import glob
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

SH = "sh"
POWERSHELL = "powershell"

# Folders whose files can make git or an editor run commands. Changing them always asks.
PROTECTED_DIRS = frozenset({".git", ".husky", ".vscode"})

MAX_COMMAND_LENGTH = 4000
MAX_GLOB_MATCHES = 500
# PowerShell cmdlets expand these even inside quotes.
_WILDCARDS = frozenset("*?[")


@dataclass(frozen=True)
class Review:
    """What auto mode needs to know about one command."""

    # Why a person has to look at it; None when every part is understood and harmless.
    reason: str | None = None
    # Workspace-relative files the command creates, changes or removes, as far as known.
    changes: tuple[str, ...] = ()
    # The command publishes to a remote (git push).
    publishes: bool = False
    # Each simple command in the line, and those that a person has to look at.
    segments: tuple[str, ...] = ()
    needs: tuple[str, ...] = ()
    # Fully read and inside its bounds, so a project's allow rule may cover it (ADR 0034).
    allowable: bool = False
    # One of the commands in `needs` deletes or rewrites files.
    removes: bool = False
    # Workspace-relative folders the commands may run in.
    folders: tuple[str, ...] = (".",)


class _Unclear(Exception):
    """The command can't be understood confidently enough to run it unasked."""


class _Consent(_Unclear):
    """Understood, but a person, or an allow rule of the project, has to agree."""


class _Removes(_Consent):
    """Deletes or rewrites files."""


def is_protected_name(part: str) -> bool:
    # Windows ignores case and trailing dots and spaces in names.
    return part.rstrip(". ").casefold() in PROTECTED_DIRS


# -- splitting a command line ------------------------------------------------


@dataclass
class _Word:
    text: str = ""
    quoted: bool = False
    glob: bool = False
    comma: bool = False


@dataclass
class _Segment:
    words: list[_Word]
    # (operator, target) for redirections to or from a file.
    redirects: list[tuple[str, str]]
    before: str = ""
    after: str = ""


# PowerShell also treats these as dashes and quotes.
_LOOKALIKES = frozenset("\u2013\u2014\u2015\u2018\u2019\u201a\u201b\u201c\u201d\u201e")
_NULL_DEVICES = frozenset({"/dev/null", "$null", "nul"})


def _split(command: str, shell: str) -> list[_Segment]:
    """The simple commands in a line. Raises for any construct not handled here."""
    text = command.replace("\r\n", "\n")
    for char in text:
        if char not in "\t\n" and (not char.isprintable() or char in _LOOKALIKES):
            raise _Unclear("unusual characters")
    powershell = shell == POWERSHELL
    segments: list[_Segment] = []
    words: list[_Word] = []
    redirects: list[tuple[str, str]] = []
    word: _Word | None = None
    redirect: str | None = None
    before = ""
    index, length = 0, len(text)

    def current() -> _Word:
        nonlocal word
        if word is None:
            word = _Word()
        return word

    def end_word() -> None:
        nonlocal word, redirect
        if word is None:
            return
        if powershell and word.text.startswith("--%"):
            raise _Unclear("stop-parsing token")
        if redirect is None:
            words.append(word)
        else:
            if word.glob:
                raise _Unclear("wildcard in a redirection")
            redirects.append((redirect, word.text))
            redirect = None
        word = None

    def end_segment(separator: str) -> None:
        nonlocal words, redirects, before
        end_word()
        if redirect is not None:
            raise _Unclear("redirection without a target")
        if words or redirects:
            segments.append(_Segment(words, redirects, before, separator))
            words, redirects = [], []
            before = separator
        elif separator != "\n":
            if separator != ";" or before in ("|", "&&", "||"):
                raise _Unclear("operator without a command")
            before = separator

    while index < length:
        char = text[index]
        following = text[index + 1] if index + 1 < length else ""
        if char in " \t":
            end_word()
        elif char in ";\n":
            end_segment(char)
        elif char == "|" or char == "&":
            if following == char:
                end_segment(char * 2)
                index += 1
            elif char == "|" and following != "&":
                end_segment("|")
            else:
                raise _Unclear("background or call operator")
        elif char in "<>":
            if char == "<" and (powershell or following in "<>&(" and following):
                raise _Unclear("input redirection")
            # A number (or PowerShell's *) right before > names the stream.
            if word is not None and not word.quoted and re.fullmatch(r"\d|\*", word.text):
                word = None
            end_word()
            if redirect is not None:
                raise _Unclear("redirection without a target")
            operator = char
            if char == ">" and following == ">":
                operator, index = ">>", index + 1
            elif char == ">" and following == "&":
                if not re.match(r"[0-9-](?![^\s;|&<>])", text[index + 2 :]):
                    raise _Unclear("redirection")
                index += 3
                continue
            elif char == ">" and following and following in "|(":
                raise _Unclear("redirection")
            redirect = operator
        elif char == "'":
            piece = current()
            piece.quoted = True
            index += 1
            while True:
                end = text.find("'", index)
                if end < 0:
                    raise _Unclear("unclosed quote")
                piece.text += text[index:end]
                if powershell and text[end + 1 : end + 2] == "'":
                    piece.text += "'"
                    index = end + 2
                    continue
                index = end
                break
        elif char == '"':
            piece = current()
            piece.quoted = True
            index += 1
            while True:
                if index >= length:
                    raise _Unclear("unclosed quote")
                inner = text[index]
                if inner == '"':
                    if powershell and text[index + 1 : index + 2] == '"':
                        piece.text += '"'
                        index += 2
                        continue
                    break
                if inner == "$" or inner == "`":
                    raise _Unclear("variable or substitution")
                if not powershell and inner == "\\" and text[index + 1 : index + 2] in ('"', "\\"):
                    index += 1
                    inner = text[index]
                piece.text += inner
                index += 1
        elif char == "\\" and not powershell:
            if not following:
                raise _Unclear("trailing backslash")
            if following != "\n":
                current().text += following
                current().quoted = True
            index += 1
        elif char == "#" and word is None:
            end = text.find("\n", index)
            index = length if end < 0 else end
            continue
        elif char == "$":
            # The one variable understood: PowerShell's $null as a place to discard output.
            if not (powershell and word is None and redirect is not None):
                raise _Unclear("variable or substitution")
            if text[index : index + 5].lower() != "$null":
                raise _Unclear("variable or substitution")
            current().text = "$null"
            index += 5
            continue
        elif char in "(){}`" or (powershell and char == "@" and word is None):
            raise _Unclear("subshell, block or substitution")
        else:
            piece = current()
            piece.text += char
            if char in "*?[":
                piece.glob = True
            elif char == ",":
                piece.comma = True
        index += 1
    end_segment("\n")
    if before in ("|", "&&", "||"):
        raise _Unclear("operator without a command")
    return segments


# -- paths -------------------------------------------------------------------


class _Scope:
    """The workspace, and the folders the next command may be running in."""

    def __init__(self, root: Path, shell: str, remote: bool) -> None:
        self.root = root.resolve()
        self.shell = shell
        self.remote = remote
        self.cwds: list[Path] = [self.root]
        self.changes: list[str] = []
        self.publishes = False
        self.expanded = 0

    def locate(self, raw: str, *, wildcard: bool = False) -> list[Path]:
        """Every file `raw` may name. Raises if any of them leaves the workspace."""
        if self.shell == POWERSHELL:
            raw = raw.replace("\\", "/")
        if not raw or raw.startswith("~"):
            raise _Unclear("home or empty path")
        absolute = Path(raw).is_absolute()
        if re.match(r"[A-Za-z]:", raw) and not absolute:
            raise _Unclear("path on another drive")
        # A device runner's folders aren't the server's, so only relative paths make sense.
        if self.remote and (absolute or raw.startswith("/")):
            raise _Unclear("absolute path on a device")
        found: list[Path] = []
        for cwd in self.cwds:
            names = [raw]
            if wildcard:
                names += self._expand(raw, cwd)
            for name in names:
                try:
                    path = (cwd / name).resolve()
                except (OSError, ValueError, RuntimeError) as exc:
                    raise _Unclear("unreadable path") from exc
                if not path.is_relative_to(self.root):
                    raise _Unclear("path outside the workspace")
                found.append(path)
        return found

    def _expand(self, pattern: str, cwd: Path) -> list[str]:
        parts = pattern.split("/")
        # A wildcard starting with a dot can match "..".
        if "**" in pattern or any(p.startswith(".") and set("*?[") & set(p) for p in parts):
            raise _Unclear("wildcard")
        matches: list[str] = []
        for match in glob.iglob(pattern, root_dir=cwd):
            matches.append(match)
            self.expanded += 1
            if self.expanded > MAX_GLOB_MATCHES:
                raise _Unclear("wildcard")
        return matches

    def protected(self, raw: str, paths: list[Path]) -> bool:
        parts = [p for path in paths for p in path.relative_to(self.root).parts]
        return any(is_protected_name(p) for p in [*parts, *re.split(r"[\\/]", raw)])

    def change(self, word: _Word) -> None:
        """Record a file the command writes or removes."""
        if word.glob or word.comma or _WILDCARDS & set(word.text):
            raise _Unclear("several files at once")
        paths = self.locate(word.text)
        for path in paths:
            relative = path.relative_to(self.root).as_posix()
            if relative not in self.changes and relative != ".":
                self.changes.append(relative)
        if self.protected(word.text, paths):
            raise _Unclear("protected folder")
        # A colon names an alternate data stream or a PowerShell drive.
        if ":" in re.sub(r"^[A-Za-z]:", "", word.text):
            raise _Unclear("unusual file name")


def _operands(scope: _Scope, args: list[_Word], *, run: bool = False) -> None:
    """Check every argument that could name a file. `run` also guards protected folders."""
    for word in args:
        text = word.text
        if text.startswith("-"):
            flag = re.match(r"--?[\w.-]*?[=:]", text)
            if flag:
                text = text[flag.end() :]
            else:
                # A value glued to a short option, such as -o/tmp/out.
                glued = re.match(r"-\w([./\\~].*|.*\.\..*)", text)
                text = glued.group(1) if glued else ""
        if not text:
            continue
        for piece in text.split(",") if word.comma else [text]:
            if not piece:
                continue
            paths = scope.locate(piece, wildcard=word.glob)
            if run and scope.protected(piece, paths):
                raise _Unclear("protected folder")


def _has_flag(args: list[_Word], long: tuple[str, ...] = (), short: str = "") -> bool:
    """Whether an option is present, allowing abbreviations and bundled letters."""
    for word in args:
        name = word.text.split("=", 1)[0]
        if name.startswith("--") and len(name) > 3:
            if any(flag.startswith(name) for flag in long):
                return True
        elif name in long:
            return True
        elif short and re.match(r"-[^-]", name) and set(short) & set(name[1:]):
            return True
    return False


# -- programs ----------------------------------------------------------------

Rule = Callable[[_Scope, str, list[_Word]], None]


def _plain(_scope: _Scope, _name: str, _args: list[_Word]) -> None:
    """Prints text or facts; touches no file."""


def _reader(long: tuple[str, ...] = (), short: str = "") -> Rule:
    def rule(scope: _Scope, name: str, args: list[_Word]) -> None:
        if _has_flag(args, long, short):
            raise _Consent(f"option of {name}")
        _operands(scope, args)

    return rule


def _uniq(scope: _Scope, _name: str, args: list[_Word]) -> None:
    if len([a for a in args if not a.text.startswith("-")]) > 1:
        raise _Unclear("uniq writes its second file")
    _operands(scope, args)


def _findstr(scope: _Scope, _name: str, args: list[_Word]) -> None:
    _operands(scope, [a for a in args if not re.fullmatch(r"/[A-Za-z](:.*)?", a.text)])


def _sed(scope: _Scope, _name: str, args: list[_Word]) -> None:
    # sed scripts can write files and run programs: only printing lines is understood.
    if len(args) < 2 or args[0].text != "-n" or not re.fullmatch(r"\d+(,\d+)?p", args[1].text):
        raise _Unclear("sed script")
    if any(a.text.startswith("-") for a in args[2:]):
        raise _Unclear("sed option")
    _operands(scope, args[2:])


def _writer(flags: str, *, sources: bool = False) -> Rule:
    """mkdir, touch, tee; with `sources`, cp and mv."""

    def rule(scope: _Scope, name: str, args: list[_Word]) -> None:
        operands: list[_Word] = []
        options = True
        for word in args:
            if options and word.text == "--":
                options = False
            elif options and word.text.startswith("-") and word.text != "-":
                if not re.fullmatch(f"-[{flags}]+", word.text):
                    raise _Consent(f"option of {name}")
            else:
                operands.append(word)
        if not sources:
            for word in operands:
                scope.change(word)
            return
        if len(operands) < 2:
            raise _Unclear(f"{name} without a destination")
        _transfer(scope, name, operands[:-1], operands[-1], removes=name in ("mv", "move-item"))

    return rule


def _transfer(
    scope: _Scope, name: str, sources: list[_Word], destination: _Word, *, removes: bool
) -> None:
    if scope.remote:
        raise _Unclear("copying or moving on a device")
    into_folder = any(p.is_dir() for p in scope.locate(destination.text))
    for source in sources:
        wildcard = source.glob or _WILDCARDS & set(source.text)
        if wildcard or source.comma or any(p.is_dir() for p in scope.locate(source.text)):
            raise _Unclear(f"{name} of a folder or several files")
        if removes:
            scope.change(source)
        else:
            _operands(scope, [source])
        if into_folder:
            leaf = re.split(r"[\\/]", source.text)[-1]
            scope.change(_Word(f"{destination.text.rstrip('/')}/{leaf}"))
    if not into_folder:
        scope.change(destination)


def _delete(scope: _Scope, _name: str, args: list[_Word]) -> None:
    for word in args:
        if not word.text.startswith("-") and not word.glob and not word.comma:
            scope.change(word)
    raise _Removes("deletes files")


def _powershell(
    positions: str, named: str, switches: str
) -> Callable[[list[_Word]], dict[str, _Word]]:
    """Binds a cmdlet's arguments. Only full parameter names are understood."""
    order, plain = positions.split(), switches.split()
    taking = [*order, *named.split()]

    def bind(args: list[_Word]) -> dict[str, _Word]:
        bound: dict[str, _Word] = {}
        positional: list[_Word] = []
        waiting: str | None = None
        for word in args:
            if waiting:
                bound[waiting], waiting = word, None
            elif word.text.startswith("-") and not word.quoted:
                name = word.text[1:].lower()
                if name in taking:
                    waiting = name
                elif name not in plain:
                    raise _Unclear("cmdlet parameter")
            else:
                positional.append(word)
        if waiting:
            raise _Unclear("cmdlet parameter")
        # -LiteralPath takes the place of the positional path.
        literal = "literalpath" in bound
        for name in order:
            if literal and name in ("path", "filepath"):
                continue
            if name not in bound and positional:
                bound[name] = positional.pop(0)
        if positional:
            raise _Unclear("cmdlet arguments")
        return bound

    return bind


def _ps_write(positions: str, named: str, switches: str) -> Rule:
    bind = _powershell(positions, named, switches)

    def rule(scope: _Scope, name: str, args: list[_Word]) -> None:
        bound = bind(args)
        target = bound.get("path") or bound.get("filepath") or bound.get("literalpath")
        if target is None:
            raise _Unclear(f"{name} without a path")
        kind = bound.get("itemtype")
        if kind is not None and kind.text.lower() not in ("file", "directory"):
            raise _Unclear("creates a link")
        scope.change(target)

    return rule


def _ps_transfer(*, removes: bool) -> Rule:
    bind = _powershell("path destination", "", "force")

    def rule(scope: _Scope, name: str, args: list[_Word]) -> None:
        bound = bind(args)
        if "path" not in bound or "destination" not in bound:
            raise _Unclear(f"{name} without both paths")
        _transfer(scope, name, [bound["path"]], bound["destination"], removes=removes)

    return rule


def _ps_read(scope: _Scope, name: str, args: list[_Word]) -> None:
    for word in args:
        text = word.text
        if word.text.startswith("-") and ":" in text:
            text = text.split(":", 1)[1]
        # env:, HKLM:, cert: and the like are not files in the workspace.
        if re.match(r"[A-Za-z]{2,}:", text):
            raise _Unclear("PowerShell provider")
    if _has_flag(args, ("-followsymlink",)):
        raise _Consent(f"option of {name}")
    _operands(scope, [replace(a, glob=a.glob or bool(_WILDCARDS & set(a.text))) for a in args])


def _runs(long: tuple[str, ...] = (), short: str = "") -> Rule:
    """Test, lint and build tools: they run project code, inside the workspace."""

    def rule(scope: _Scope, name: str, args: list[_Word]) -> None:
        if _has_flag(args, long, short):
            raise _Consent(f"option of {name}")
        _operands(scope, args, run=True)

    return rule


_pytest = _runs(("--basetemp",))


def _python(scope: _Scope, name: str, args: list[_Word]) -> None:
    for position, word in enumerate(args):
        text, rest = word.text, args[position + 1 :]
        if text in ("--version", "-V"):
            return
        if text in ("-B", "-u", "-O", "-OO", "-I", "-E", "-s", "-q", "-b", "-v"):
            continue
        if text == "-m" and rest:
            module = rest[0].text
            if module in ("pytest", "mypy", "ruff", "black"):
                return _PROGRAMS_BOTH[module](scope, module, rest[1:])
            if module not in ("unittest", "compileall", "py_compile"):
                raise _Consent("Python module")
            return _operands(scope, rest[1:], run=True)
        if text.startswith("-"):
            raise _Unclear("inline or interactive Python")
        return _operands(scope, args[position:], run=True)
    raise _Unclear("interactive Python")


def _node(scope: _Scope, _name: str, args: list[_Word]) -> None:
    if [a.text for a in args] in (["--version"], ["-v"]):
        return
    if args and args[0].text == "--test":
        args = args[1:]
    elif not args or args[0].text.startswith("-"):
        raise _Unclear("inline or interactive Node")
    _operands(scope, args, run=True)


_SCRIPTS = re.compile(r"(test|lint|build|check|typecheck|type-check|format:check)([:_-][\w:-]+)?")


def _package_manager(scope: _Scope, name: str, args: list[_Word]) -> None:
    words = [a.text for a in args]
    if words in (["--version"], ["-v"]):
        return
    if words[:1] == ["run"]:
        words = words[1:]
    elif words[:1] not in (["test"], ["t"]):
        raise _Consent(f"{name} command")
    script = words[0] if words else ""
    if script != "t" and not _SCRIPTS.fullmatch(script):
        raise _Consent(f"{name} script")
    if "fix" in script or "write" in script or _has_flag(args, ("--fix", "--write")):
        raise _Removes("rewrites files")
    _operands(scope, args, run=True)


def _formatter(rewrites: tuple[str, ...], checks: tuple[str, ...] = ()) -> Rule:
    """Linters and formatters: fine when they only report."""

    def rule(scope: _Scope, name: str, args: list[_Word]) -> None:
        if checks:
            if not _has_flag(args, checks):
                raise _Removes("rewrites files")
        elif _has_flag(args, rewrites):
            raise _Removes("rewrites files")
        if _has_flag(args, ("-o", "--output-file")):
            raise _Consent(f"option of {name}")
        _operands(scope, args, run=True)

    return rule


_FIXES = ("--fix", "--fix-only", "--unsafe-fixes", "--add-noqa", "--config")
_black = _formatter((), ("--check", "--diff"))


def _ruff(scope: _Scope, _name: str, args: list[_Word]) -> None:
    command = args[0].text if args else ""
    if command == "check":
        _formatter(_FIXES)(scope, "ruff", args[1:])
    elif command == "format":
        _black(scope, "ruff", args[1:])
    elif command not in ("--version", "version"):
        raise _Consent("ruff command")


def _subcommand(allowed: str, long: tuple[str, ...] = ()) -> Rule:
    def rule(scope: _Scope, name: str, args: list[_Word]) -> None:
        command = args[0].text if args else ""
        if command == "fmt" and name == "cargo" and _has_flag(args, ("--check",)):
            return _operands(scope, args[1:], run=True)
        if command not in allowed.split() or _has_flag(args, long):
            raise _Consent(f"{name} command")
        _operands(scope, args[1:], run=True)

    return rule


def _make(scope: _Scope, _name: str, args: list[_Word]) -> None:
    targets = [a.text for a in args if not a.text.startswith("-")]
    if not targets or any(t not in ("test", "lint", "check", "build") for t in targets):
        raise _Consent("make target")
    if any(a.text.startswith("-") and a.text not in ("-s", "-k") for a in args):
        raise _Consent("make option")
    _operands(scope, args, run=True)


def _uv(scope: _Scope, name: str, args: list[_Word]) -> None:
    if len(args) < 2 or args[0].text != "run" or args[1].text.startswith("-"):
        raise _Consent(f"{name} command")
    _program(scope, args[1:])


def _npx(scope: _Scope, _name: str, args: list[_Word]) -> None:
    # Only tools already installed here: npx downloads anything it can't find.
    tool = args[0].text if args else ""
    if tool not in ("vitest", "jest", "tsc", "eslint", "prettier"):
        raise _Consent("npx package")
    if not any((cwd / "node_modules" / ".bin" / tool).exists() for cwd in scope.cwds):
        raise _Consent("npx package")
    _PROGRAMS_BOTH[tool](scope, tool, args[1:])


_GIT_READS = "status diff log show rev-parse ls-files ls-tree blame grep describe shortlog"


def _git(scope: _Scope, _name: str, args: list[_Word]) -> None:
    if args and args[0].text == "--no-pager":
        args = args[1:]
    if not args:
        raise _Unclear("git command")
    command, rest = args[0].text, args[1:]
    words = [a.text for a in rest]
    if command == "--version":
        return
    if command.startswith("-"):
        raise _Unclear("git option")
    if _has_flag(rest, ("--output", "--ext-diff", "--open-files-in-pager", "--exec")):
        raise _Unclear("git option")
    if command == "grep" and _has_flag(rest, short="O"):
        raise _Unclear("git option")
    if command in _GIT_READS.split():
        _operands(scope, rest)
    elif command in ("add", "commit"):
        short = "f" if command == "add" else "n"
        if _has_flag(rest, ("--amend", "--force", "--no-verify"), short):
            raise _Unclear("git option")
        messages = {i + 1 for i, w in enumerate(words) if re.fullmatch(r"-[a-z]*m|--message", w)}
        _operands(
            scope,
            [a for i, a in enumerate(rest) if i not in messages and not a.text.startswith("-m")],
        )
    elif command == "branch":
        listing = ("-a", "-r", "-v", "-vv", "--all", "--list", "--show-current")
        if any(w not in listing for w in words):
            raise _Unclear("changes branches")
    elif command == "remote":
        if words not in ([], ["-v"]):
            raise _Unclear("changes remotes")
    elif command in ("checkout", "switch"):
        if len(words) != 2 or words[0] != ("-b" if command == "checkout" else "-c"):
            raise _Unclear("can discard changes")
    elif command == "fetch":
        if any(w not in ("origin", "--prune") for w in words):
            raise _Unclear("git option")
    elif command == "push":
        for word in words:
            if word.startswith("-") and word not in ("-u", "--set-upstream"):
                raise _Unclear("git push option")
            # Names only: a remote given as a path or URL is not the project's remote.
            if not word.startswith("-") and not re.fullmatch(r"\w[\w./-]*", word):
                raise _Unclear("git push target")
            if ".." in word:
                raise _Unclear("git push target")
        scope.publishes = True
    else:
        raise _Unclear("git command")


_PROGRAMS_BOTH: dict[str, Rule] = {
    **dict.fromkeys(("echo", "printf", "pwd", "true", "false", "whoami", "which"), _plain),
    "where": _plain,
    "git": _git,
    "python": _python,
    "python3": _python,
    "py": _python,
    "pytest": _pytest,
    "py.test": _pytest,
    "mypy": _runs(("--install-types",)),
    "pyright": _runs(("--createstub",)),
    "flake8": _runs(("--output-file",)),
    "ruff": _ruff,
    "black": _black,
    "node": _node,
    "npm": _package_manager,
    "pnpm": _package_manager,
    "yarn": _package_manager,
    "npx": _npx,
    "uv": _uv,
    "poetry": _uv,
    "vitest": _runs(("-u", "--update")),
    "jest": _runs(("-u", "--updateSnapshot")),
    "tsc": _runs(("--init",)),
    "eslint": _formatter(("--fix",)),
    "prettier": _formatter(("-w", "--write")),
    "cargo": _subcommand("test check build clippy --version", ("--fix", "--config")),
    "go": _subcommand("test vet build version", ("-exec", "-toolexec", "-vettool")),
    "dotnet": _subcommand("test build --version"),
    "make": _make,
    "findstr": _findstr,
}

_PROGRAMS_SH: dict[str, Rule] = {
    **_PROGRAMS_BOTH,
    "date": _reader(("--set",), "s"),
    "uname": _reader(),
    **dict.fromkeys(
        ("ls", "dir", "cat", "head", "tail", "wc", "cmp", "diff", "cut", "tr", "stat", "du"),
        _reader(),
    ),
    **dict.fromkeys(("df", "basename", "dirname", "realpath", "sleep", "test"), _reader()),
    **dict.fromkeys(("sha256sum", "sha1sum", "md5sum"), _reader()),
    "grep": _reader(("--dereference-recursive",), "R"),
    "rg": _reader(("--follow", "--pre", "--hostname-bin"), "L"),
    "find": _reader(
        ("-exec", "-execdir", "-ok", "-okdir", "-delete", "-follow", "-L", "-files0-from")
        + ("-fprint", "-fprint0", "-fprintf", "-fls")
    ),
    "sort": _reader(("--output", "--compress-program", "--files0-from"), "o"),
    "tree": _reader(short="ol"),
    "file": _reader(("--compile",), "C"),
    "uniq": _uniq,
    "sed": _sed,
    "mkdir": _writer("pv"),
    "touch": _writer("acm"),
    "tee": _writer("ai"),
    "cp": _writer("fnpviu", sources=True),
    "mv": _writer("fnvi", sources=True),
    **dict.fromkeys(("rm", "rmdir", "unlink"), _delete),
}

_set_content = _ps_write("path value", "encoding literalpath", "nonewline force")
_copy, _move = _ps_transfer(removes=False), _ps_transfer(removes=True)
_new_item = _ps_write("path", "itemtype value", "force")
_tee_object = _ps_write("filepath", "literalpath", "append")

_PROGRAMS_POWERSHELL: dict[str, Rule] = {
    **_PROGRAMS_BOTH,
    **dict.fromkeys(("write-output", "write-host", "get-date", "get-location", "gl"), _plain),
    **dict.fromkeys(("get-childitem", "gci", "ls", "dir", "get-content", "gc"), _ps_read),
    **dict.fromkeys(("cat", "type", "select-string", "sls", "test-path", "get-item"), _ps_read),
    **dict.fromkeys(("gi", "resolve-path", "measure-object", "measure"), _ps_read),
    **dict.fromkeys(("select-object", "select", "sort-object", "sort"), _ps_read),
    **dict.fromkeys(("format-table", "ft", "format-list", "fl", "out-string"), _ps_read),
    **dict.fromkeys(("set-content", "add-content", "sc", "ac"), _set_content),
    "out-file": _ps_write("filepath", "encoding literalpath", "append nonewline force"),
    **dict.fromkeys(("tee-object", "tee"), _tee_object),
    **dict.fromkeys(("new-item", "ni"), _new_item),
    **dict.fromkeys(("mkdir", "md"), _writer("p")),
    **dict.fromkeys(("copy-item", "cp", "copy", "cpi"), _copy),
    **dict.fromkeys(("move-item", "mv", "move", "mi"), _move),
    **dict.fromkeys(("remove-item", "rm", "ri", "del", "erase", "rd", "rmdir"), _delete),
}

# Programs that run other programs or code given on the command line: no rule covers them.
_WRAPPERS = frozenset(
    "sh bash zsh dash ksh fish cmd powershell pwsh eval exec command env xargs sudo su doas "
    "nohup time timeout nice wsl ssh awk gawk perl ruby php iex invoke-expression "
    "invoke-command start start-process".split()
)
_PROTECTED_MENTION = re.compile(r"(?<![\w])\.(git|husky|vscode)(?![\w])", re.IGNORECASE)
_CHANGE_DIRECTORY = {SH: {"cd"}, POWERSHELL: {"cd", "set-location", "sl", "chdir"}}
_SAFE_VARIABLES = frozenset({"CI", "NODE_ENV", "PYTHONDONTWRITEBYTECODE", "FORCE_COLOR"})
# Programs a project keeps in these folders may be called by path.
_LOCAL_BINARIES = re.compile(r"(\./)?([\w.-]+/)*(\.venv|venv|node_modules)/(Scripts|bin|\.bin)/")


def _program(scope: _Scope, words: list[_Word]) -> None:
    """Apply the rule for the program that `words` starts."""
    head = words[0]
    if head.quoted or head.glob or head.comma:
        raise _Unclear("program name")
    name = head.text
    if scope.shell == POWERSHELL:
        name = name.replace("\\", "/")
    if "/" in name:
        if not _LOCAL_BINARIES.match(name):
            raise _Unclear("program given by path")
        scope.locate(name)
        name = name.rsplit("/", 1)[1]
    if scope.shell == POWERSHELL:
        name = name.lower()
    name = re.sub(r"\.(exe|cmd)$", "", name)
    programs = _PROGRAMS_POWERSHELL if scope.shell == POWERSHELL else _PROGRAMS_SH
    rule = programs.get(name)
    if rule is None:
        raise _Consent("unknown program")
    rule(scope, name, words[1:])


def _segment(scope: _Scope, segment: _Segment) -> None:
    for operator, target in segment.redirects:
        if target.lower() in _NULL_DEVICES:
            continue
        if operator == "<":
            _operands(scope, [_Word(target)])
        else:
            scope.change(_Word(target))
    words = segment.words
    while words and scope.shell == SH and (found := re.match(r"(\w+)=", words[0].text)):
        if found.group(1) not in _SAFE_VARIABLES:
            raise _Unclear("sets a variable")
        words = words[1:]
    if not words:
        return
    try:
        _program(scope, words)
    except _Consent:
        _bounded(scope, words)
        raise


def _bounded(scope: _Scope, words: list[_Word]) -> None:
    """What still has to hold before an allow rule may cover a command."""
    for word in words:
        leaf = re.split(r"[\\/]", word.text)[-1].lower()
        if re.sub(r"\.(exe|cmd)$", "", leaf) in _WRAPPERS:
            raise _Unclear("runs another program")
    for word in words[1:]:
        if _PROTECTED_MENTION.search(word.text):
            raise _Unclear("protected folder")
    _operands(scope, words[1:], run=True)


def review(command: str, root: Path, shell: str, *, remote: bool = False) -> Review:
    """What running `command` in `root` would need a person for."""
    if len(command) > MAX_COMMAND_LENGTH:
        return Review("too long to check")
    try:
        segments = _split(command, shell)
    except _Unclear as exc:
        return Review(str(exc))
    scope = _Scope(root, shell, remote)
    reason: str | None = None
    texts: list[str] = []
    needs: list[str] = []
    hard = removes = False
    folders = [*scope.cwds]
    # Folders the line may still be in if a cd did not take effect.
    fallback: list[Path] = []
    for segment in segments:
        if segment.before in (";", "\n", "||"):
            scope.cwds = list(dict.fromkeys([*scope.cwds, *fallback]))
        text = " ".join(word.text for word in segment.words)
        texts.append(text)
        try:
            head = segment.words[0].text if segment.words else ""
            if shell == POWERSHELL:
                head = head.lower()
            if head in _CHANGE_DIRECTORY[shell]:
                piped = "|" in (segment.before, segment.after)
                if len(segment.words) != 2 or segment.redirects or piped:
                    raise _Unclear("change of folder")
                if any(s.after == "||" for s in segments):
                    raise _Unclear("change of folder")
                target = segment.words[1]
                if target.glob or _WILDCARDS & set(target.text) or target.text.startswith("-"):
                    raise _Unclear("change of folder")
                folders = scope.locate(target.text)
                if not all(f.is_dir() for f in folders):
                    raise _Unclear("folder does not exist")
                fallback = list(dict.fromkeys([*fallback, *scope.cwds]))
                scope.cwds = list(dict.fromkeys(folders))
            else:
                _segment(scope, segment)
        except _Consent as exc:
            reason = reason or str(exc)
            needs.append(text)
            removes = removes or isinstance(exc, _Removes)
        except _Unclear as exc:
            reason = reason or str(exc)
            hard = True
        folders += scope.cwds
    return Review(
        reason,
        tuple(scope.changes),
        scope.publishes,
        tuple(texts),
        tuple(needs),
        bool(needs) and not hard,
        removes,
        tuple(dict.fromkeys(f.relative_to(scope.root).as_posix() for f in folders)),
    )
