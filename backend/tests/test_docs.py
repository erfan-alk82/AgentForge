"""Endpoints named in the API guide exist, and relative links in the docs resolve."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
ENDPOINT = re.compile(r"`(GET|POST|PUT|PATCH|DELETE) (/[^\s`]+)`")
LINK = re.compile(r"\]\(([^)\s#]+)(?:#[^)]*)?\)")
PAGES = sorted(
    [
        ROOT / "README.md",
        ROOT / "CONTRIBUTING.md",
        ROOT / "examples" / "README.md",
        ROOT / "docs" / "README.md",
        *(ROOT / "docs" / "guides").glob("*.md"),
        *(ROOT / "docs" / "architecture").glob("*.md"),
    ]
)


def test_api_guide_names_real_endpoints(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    guide = (ROOT / "docs" / "guides" / "api.md").read_text(encoding="utf-8")
    named = ENDPOINT.findall(guide)

    assert named
    assert [f"{m} {p}" for m, p in named if m.lower() not in paths.get(p, {})] == []


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_relative_links_resolve(page: Path) -> None:
    links = LINK.findall(page.read_text(encoding="utf-8"))
    local = [link for link in links if "://" not in link and not link.startswith("mailto:")]

    assert [link for link in local if not (page.parent / link).exists()] == []
