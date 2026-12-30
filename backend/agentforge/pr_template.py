"""A repository's own pull request template, followed when its settings say so (#202, #205).

The template is read from the base branch on GitHub, not from the task's folder, so work an
agent did cannot change what gets sent. Mentions and issue numbers in it are broken.
"""

from __future__ import annotations

import base64
import binascii
import re

from agentforge.github_service import GitHubClient, GitHubError

PATHS = (
    ".github/pull_request_template.md",
    ".github/PULL_REQUEST_TEMPLATE.md",
    "pull_request_template.md",
    "PULL_REQUEST_TEMPLATE.md",
    "docs/pull_request_template.md",
    "docs/PULL_REQUEST_TEMPLATE.md",
)
MAX_CHARS = 20_000
# Where the description of the change goes, if the template has such a heading.
SUMMARY = re.compile(r"(?im)^#{1,4}[ \t]*(summary|description|what|changes?)\b.*$")


async def fetch(client: GitHubClient, repo: str, ref: str) -> str | None:
    for path in PATHS:
        try:
            found = await client.request(
                "GET", f"/repos/{repo}/contents/{path}", params={"ref": ref}
            )
            text = base64.b64decode(found["content"]).decode("utf-8", "replace")
        except GitHubError as exc:
            if exc.status == 404:
                continue
            raise
        except (KeyError, TypeError, binascii.Error):
            continue  # a folder or something that is not a file
        return _quiet(text.replace("\r\n", "\n").strip()[:MAX_CHARS]) or None
    return None


def fill(template: str, description: str) -> str:
    """The template with the description under its summary heading, else after it."""
    found = SUMMARY.search(template)
    if found is None:
        return f"{description}\n\n{template}"
    at = found.end()
    return f"{template[:at]}\n\n{description}\n{template[at:]}"


def _quiet(text: str) -> str:
    # Headings keep their "#"; only "#12" and "@name" would act.
    return re.sub(r"#(?=\d)", "#\u200b", text.replace("@", "@\u200b"))
