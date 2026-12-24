# Examples

No example needs a paid model or contains a key. Agents need a model that supports tool
calling, which can be a local one. `backend/tests/test_examples.py` installs every example
through the app, so they stay valid.

## Workflows

Each file is an [agent package](../docs/guides/agent-packages.md) with its agents and
workflow. Install one with **Agents & workflows → Packages**: open the file, press
**Review**, then **Install**. Remove the package to delete what it created.

| File | What it does |
| --- | --- |
| [bug-fix.agentpkg.json](workflows/bug-fix.agentpkg.json) | A planner, an executor and a reviewer fix a bug with a test |
| [project-overview.agentpkg.json](workflows/project-overview.agentpkg.json) | Two agents read a project in parallel; a third writes `OVERVIEW.md` |

Installing never changes your approval settings.

## Skills

Add this folder as a source: **Skills → Marketplace → Sources**, kind **Local folder**,
location the full path of `examples`. Then install the skills you want. If you limit folders
with `AGENTFORGE_WORKSPACE_ROOTS`, the folder must be inside one of them.

| Skill | What it asks of an agent |
| --- | --- |
| [careful-refactor](skills/careful-refactor/SKILL.md) | Restructure without changing behaviour |
| [change-summary](skills/change-summary/SKILL.md) | Report what changed and what was not checked |
