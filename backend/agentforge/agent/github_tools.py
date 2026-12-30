"""GitHub tools for agents. Offered only when GitHub is connected.

Reading is free; anything that changes GitHub or pushes code needs approval.
The token never reaches the model: API calls add it as a header, git gets it
through environment-scoped config, and all output is scrubbed.
"""

from __future__ import annotations

import asyncio
import os
import re
import subprocess
from typing import Any

from agentforge.agent.errors import WorkspaceError
from agentforge.agent.tool_base import Tool, string_arg
from agentforge.github_service import GitHubClient, GitHubError, check_repo
from agentforge.gitops import git
from agentforge.repos import Action, RepoSettings, origin_repo

MAX_BODY_CHARS = 4000
LIST_LIMIT = 30
BRANCH_PATTERN = re.compile(r"^(?!-)[A-Za-z0-9._/-]{1,200}$")
GIT_OUTPUT_CHARS = 8000


def _client(ws: Any) -> GitHubClient:
    client = getattr(ws, "github", None)
    if client is None:
        raise WorkspaceError("GitHub is not connected. Ask the user to connect it in Integrations.")
    return client


def _repo(args: dict[str, Any]) -> str:
    try:
        return check_repo(string_arg(args, "repo"))
    except GitHubError as exc:
        raise WorkspaceError(str(exc)) from exc


async def _call(ws: Any, method: str, path: str, **kwargs: Any) -> Any:
    try:
        return await _client(ws).request(method, path, **kwargs)
    except GitHubError as exc:
        raise WorkspaceError(str(exc)) from exc


def _rules(ws: Any, repo: str | None) -> RepoSettings | None:
    """The project's rules for `repo`; None when it isn't connected."""
    repos = getattr(ws, "repos", None)
    return repos.effective(repo) if repos is not None and repo else None


async def _pushed_repo(ws: Any, args: dict[str, Any]) -> str | None:
    """The repository `git_push` would send to, read from the folder's origin."""
    client = getattr(ws, "github", None)
    if client is None:
        return None
    try:
        return await origin_repo(ws.resolve(args.get("path") or "."), client.web_host)
    except (WorkspaceError, TypeError):
        return None


def _gate(action: Action) -> Any:
    async def gate(ws: Any, args: dict[str, Any]) -> str | None:
        repo = await _pushed_repo(ws, args) if action == "push" else args.get("repo")
        name = repo if isinstance(repo, str) else None
        rules = _rules(ws, name)
        mode = rules.mode(action) if rules else None
        repos = getattr(ws, "repos", None)
        if action != "read" and mode != "off" and repos is not None and repos.may_leak(name):
            return "ask"  # a person checks that private text does not leave with it
        return mode

    return gate


def _only_stricter(gate: Any) -> Any:
    """A rule that can switch a tool off or make it ask, never skip the task's permissions."""

    async def stricter(ws: Any, args: dict[str, Any]) -> str | None:
        rule = await gate(ws, args)
        return rule if rule in ("off", "ask") else None

    return stricter


def _clip(text: str | None) -> str:
    text = text or ""
    return text if len(text) <= MAX_BODY_CHARS else text[:MAX_BODY_CHARS] + "…"


async def _repo_info(ws: Any, args: dict[str, Any]) -> str:
    repo = await _call(ws, "GET", f"/repos/{_repo(args)}")
    return (
        f"{repo['full_name']} ({'private' if repo['private'] else 'public'})\n"
        f"Default branch: {repo['default_branch']}\n"
        f"Description: {repo.get('description') or '-'}\n"
        f"Open issues: {repo.get('open_issues_count', 0)}\nURL: {repo['html_url']}"
    )


async def _list_issues(ws: Any, args: dict[str, Any]) -> str:
    state = string_arg(args, "state", default="open")
    items = await _call(
        ws, "GET", f"/repos/{_repo(args)}/issues", params={"state": state, "per_page": LIST_LIMIT}
    )
    issues = [i for i in items if "pull_request" not in i]
    lines = [f"#{i['number']} [{i['state']}] {i['title']}" for i in issues]
    return "\n".join(lines) or f"No {state} issues."


async def _get_issue(ws: Any, args: dict[str, Any]) -> str:
    number = int(args.get("number", 0))
    issue = await _call(ws, "GET", f"/repos/{_repo(args)}/issues/{number}")
    return f"#{issue['number']} [{issue['state']}] {issue['title']}\n\n{_clip(issue.get('body'))}"


async def _list_pulls(ws: Any, args: dict[str, Any]) -> str:
    state = string_arg(args, "state", default="open")
    pulls = await _call(
        ws, "GET", f"/repos/{_repo(args)}/pulls", params={"state": state, "per_page": LIST_LIMIT}
    )
    lines = [
        f"#{p['number']} [{p['state']}] {p['title']} ({p['head']['ref']} -> {p['base']['ref']})"
        for p in pulls
    ]
    return "\n".join(lines) or f"No {state} pull requests."


async def _create_issue(ws: Any, args: dict[str, Any]) -> str:
    payload = {"title": string_arg(args, "title"), "body": string_arg(args, "body", default="")}
    issue = await _call(ws, "POST", f"/repos/{_repo(args)}/issues", json=payload)
    return f"Created issue #{issue['number']}: {issue['html_url']}"


async def _comment(ws: Any, args: dict[str, Any]) -> str:
    number = int(args.get("number", 0))
    payload = {"body": string_arg(args, "body")}
    comment = await _call(
        ws, "POST", f"/repos/{_repo(args)}/issues/{number}/comments", json=payload
    )
    return f"Commented: {comment['html_url']}"


async def _create_pull_request(ws: Any, args: dict[str, Any]) -> str:
    payload = {
        "title": string_arg(args, "title"),
        "head": string_arg(args, "head"),
        "base": string_arg(args, "base"),
        "body": string_arg(args, "body", default=""),
        "draft": _draft(ws, args),
    }
    repo = _repo(args)
    pull = await _call(ws, "POST", f"/repos/{repo}/pulls", json=payload)
    opened = f"Opened pull request #{pull['number']}: {pull['html_url']}"
    missed = await add_to_pull(_client(ws), repo, int(pull["number"]), _rules(ws, repo))
    return f"{opened}\n{missed}" if missed else opened


def _draft(ws: Any, args: dict[str, Any]) -> bool:
    rules = _rules(ws, str(args.get("repo", "")))
    return bool(args.get("draft", bool(rules and rules.pr_draft)))


async def _pull_preview(ws: Any, args: dict[str, Any]) -> str | None:
    """What the project's rules add to the pull request, so the approval covers it."""
    rules = _rules(ws, str(args.get("repo", "")))
    if rules is None:
        return None
    lines = [f"Draft: {'yes' if _draft(ws, args) else 'no'}"]
    for title, names in (
        ("Labels", rules.labels),
        ("Reviewers", rules.reviewers),
        ("Assignees", rules.assignees),
    ):
        if names:
            lines.append(f"{title}: {', '.join(names)}")
    return "\n".join(lines)


async def add_to_pull(
    client: GitHubClient, repo: str, number: int, rules: RepoSettings | None
) -> str:
    """Add the rules' labels, assignees and reviewers. Returns what could not be added."""
    if rules is None:
        return ""
    steps = (
        ("labels", f"/repos/{repo}/issues/{number}/labels", "labels", rules.labels),
        ("assignees", f"/repos/{repo}/issues/{number}/assignees", "assignees", rules.assignees),
        (
            "reviewers",
            f"/repos/{repo}/pulls/{number}/requested_reviewers",
            "reviewers",
            rules.reviewers,
        ),
    )
    failed = []
    for what, path, key, names in steps:
        if not names:
            continue
        try:
            await client.request("POST", path, json={key: names})
        except GitHubError as exc:
            failed.append(f"Could not add {what}: {exc}")
    return "\n".join(failed)


def _run_git(ws: Any, argv: list[str], cwd: Any, repo: str | None) -> str:
    client = _client(ws)
    try:
        env = {**os.environ, **client.git_env(repo)}
    except GitHubError as exc:
        raise WorkspaceError(str(exc)) from exc
    try:
        done = subprocess.run(
            # The repository is untrusted and `env` carries the token: none of its hooks
            # or fsmonitor programs may run in this process tree.
            ["git", "-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor=false", *argv],
            cwd=cwd,
            env=env,
            capture_output=True,
            timeout=ws.command_timeout_s,
            stdin=subprocess.DEVNULL,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise WorkspaceError("git timed out.") from exc
    except OSError as exc:
        raise WorkspaceError(f"Could not run git: {exc.strerror}") from exc
    output = (done.stdout + done.stderr).decode("utf-8", errors="replace")
    output = client.scrub(output)[-GIT_OUTPUT_CHARS:]
    if done.returncode != 0:
        raise WorkspaceError(f"git {argv[0]} failed (exit {done.returncode}):\n{output}")
    return output or f"git {argv[0]} succeeded."


async def _git_clone(ws: Any, args: dict[str, Any]) -> str:
    repo = _repo(args)
    target = ws.resolve(string_arg(args, "directory", default=repo.split("/")[1]))
    if target.exists():
        raise WorkspaceError(f"'{ws.display(target)}' already exists in the workspace.")
    url = f"https://{_client(ws).web_host}/{repo}.git"
    output = await asyncio.to_thread(_run_git, ws, ["clone", url, str(target)], ws.root, repo)
    return f"Cloned {repo} into {ws.display(target)}.\n{output}".strip()


async def _git_push(ws: Any, args: dict[str, Any]) -> str:
    branch = string_arg(args, "branch")
    if not BRANCH_PATTERN.match(branch):
        raise WorkspaceError("Invalid branch name.")
    cwd = ws.resolve(string_arg(args, "path", default="."))
    await _refuse_base_push(ws, args, branch)
    remote = await origin_repo(cwd, _client(ws).web_host)
    return await asyncio.to_thread(_run_git, ws, ["push", "-u", "origin", branch], cwd, remote)


async def _refuse_base_push(ws: Any, args: dict[str, Any], branch: str) -> None:
    """Pushing to a connected repository's base branch is never allowed."""
    repo = await _pushed_repo(ws, args)
    rules = _rules(ws, repo)
    if rules is None:
        return
    name = branch.removeprefix("refs/").removeprefix("heads/")
    if name == "HEAD":
        name = await git(ws.resolve(args.get("path") or "."), "rev-parse", "--abbrev-ref", "HEAD")
    link = ws.repos.find(repo)
    bases = {b.lower() for b in (rules.base_branch, link.default_branch) if b}
    if name.lower() in bases:
        raise WorkspaceError(f"Pushing to the base branch '{name}' is not allowed. Use another.")


def _schema(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": required}


REPO = {"repo": {"type": "string", "description": "owner/name, e.g. octocat/hello-world"}}
STATE = {"state": {"type": "string", "enum": ["open", "closed", "all"]}}
NUMBER = {"number": {"type": "integer"}}
TEXT = {"type": "string"}


def _tool(
    name: str,
    description: str,
    schema: dict[str, Any],
    approval: bool,
    handler: Any,
    action: Action,
    preview: Any = None,
) -> Tool:
    gate = _gate(action)
    if name == "git_clone":
        gate = _only_stricter(gate)  # it writes to the folder, so "read: allowed" is not enough
    return Tool(
        name,
        description,
        schema,
        approval,
        handler,
        preview=preview,
        integration="github",
        gate=gate,
    )


GITHUB_TOOLS: tuple[Tool, ...] = (
    _tool(
        "github_repo_info",
        "Show a GitHub repository's details.",
        _schema(REPO, ["repo"]),
        False,
        _repo_info,
        "read",
    ),
    _tool(
        "github_list_issues",
        "List issues of a repository.",
        _schema({**REPO, **STATE}, ["repo"]),
        False,
        _list_issues,
        "read",
    ),
    _tool(
        "github_get_issue",
        "Read one issue.",
        _schema({**REPO, **NUMBER}, ["repo", "number"]),
        False,
        _get_issue,
        "read",
    ),
    _tool(
        "github_list_pull_requests",
        "List pull requests.",
        _schema({**REPO, **STATE}, ["repo"]),
        False,
        _list_pulls,
        "read",
    ),
    _tool(
        "github_create_issue",
        "Open an issue. The user must approve.",
        _schema({**REPO, "title": TEXT, "body": TEXT}, ["repo", "title"]),
        True,
        _create_issue,
        "open_issues",
    ),
    _tool(
        "github_comment",
        "Comment on an issue or pull request. The user must approve.",
        _schema({**REPO, **NUMBER, "body": TEXT}, ["repo", "number", "body"]),
        True,
        _comment,
        "comment",
    ),
    _tool(
        "github_create_pull_request",
        "Open a pull request from a pushed branch (head) into base. The user must approve.",
        _schema(
            {
                **REPO,
                "title": TEXT,
                "head": TEXT,
                "base": TEXT,
                "body": TEXT,
                "draft": {"type": "boolean"},
            },
            ["repo", "title", "head", "base"],
        ),
        True,
        _create_pull_request,
        "open_prs",
        _pull_preview,
    ),
    _tool(
        "git_clone",
        "Clone a GitHub repository into the workspace (authenticated). The user must approve.",
        _schema({**REPO, "directory": TEXT}, ["repo"]),
        True,
        _git_clone,
        "read",
    ),
    _tool(
        "git_push",
        "Push a branch of a cloned repository to origin (authenticated). Commit with run_command "
        "first. The user must approve.",
        _schema(
            {
                "branch": TEXT,
                "path": {"type": "string", "description": "Repo folder in the workspace."},
            },
            ["branch"],
        ),
        True,
        _git_push,
        "push",
    ),
)
