"""Which model tier a planned task needs, and why (ADR 0025).

The product owner says which files each task touches; these rules turn that into a tier,
so the same plan is always routed the same way and the reason can be read.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from agentforge.models import ModelTier

MANY_FILES = 3


# The default tier of each kind of task; the history is compared against these (ADR 0032).
KIND_TIERS: dict[str, ModelTier] = {
    "tests": "economy",
    "single_file": "economy",
    "untested_file": "mid",
    "one_module": "mid",
    "many_files": "strong",
    "cross_module": "strong",
    "unplanned": "default",
}


def route(files: list[str], repository: list[str]) -> tuple[ModelTier, str]:
    """The tier for a task touching `files`, given the files already in the repository."""
    kind, why = classify(files, repository)
    return KIND_TIERS[kind], why


def classify(files: list[str], repository: list[str]) -> tuple[str, str]:
    """What kind of task touches `files`, and why it is that kind."""
    paths = [PurePosixPath(f.strip().replace("\\", "/")) for f in files if f.strip()]
    changed = [p for p in dict.fromkeys(paths) if not _is_test(p)]
    if not changed:
        if paths:
            return "tests", "only test files change"
        return "unplanned", "the plan names no files, so the model is left as it is"
    modules = sorted({str(p.parent) for p in changed})
    if len(modules) > 1:
        return "cross_module", f"cross-module change: {', '.join(modules)}"
    if len(changed) > MANY_FILES:
        return "many_files", f"{len(changed)} files change in {modules[0]}"
    if len(changed) > 1:
        return "one_module", f"{len(changed)} files change in one module"
    if len(changed) < len(paths) or _has_test(changed[0], repository):
        return "single_file", f"a single file, {changed[0]}, with tests"
    return "untested_file", f"a single file, {changed[0]}, with no tests found"


def _is_test(path: PurePosixPath) -> bool:
    name = path.name.lower()
    return (
        name.startswith("test_")
        or path.stem.lower().endswith("_test")
        or ".test." in name
        or ".spec." in name
        or "tests" in path.parts[:-1]
    )


def _has_test(path: PurePosixPath, repository: list[str]) -> bool:
    stem = path.stem.lower()
    names = (f"test_{stem}.", f"{stem}_test.", f"{stem}.test.", f"{stem}.spec.")
    return any(PurePosixPath(other).name.lower().startswith(names) for other in repository)
