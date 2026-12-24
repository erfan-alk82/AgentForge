# Skills and the skill marketplace

A skill is a `SKILL.md` file: guidance an agent follows, such as "write the failing test
first". Skills are only read. AgentForge never executes skill content, and a skill can't
change the approval rules.

## Sources

**Skills → Marketplace → Sources** lists where skills come from. ECC
([ecc.tools](https://ecc.tools)) is built in. You can add:

| Kind               | Location                         | Layout                                             |
| ------------------ | -------------------------------- | -------------------------------------------------- |
| GitHub repository  | `owner/repository` (+ branch/tag) | `<skills folder>/<name>/SKILL.md`                  |
| Local folder       | a folder path                    | `<name>/SKILL.md` or `skills/<name>/SKILL.md`      |
| Registry index     | an http(s) URL to a JSON file    | see below                                          |

A source is checked when you add it. If a source can't be reached later, the marketplace says
so and keeps showing its last good listing; other sources keep working. GitHub listings are
cached for an hour (**Refresh** reloads them). Connect GitHub in Integrations for a higher
rate limit. Local folders follow the same allowed roots as workspaces
(`AGENTFORGE_WORKSPACE_ROOTS`).

### Registry index format

```json
{
  "skills": [
    {
      "name": "deploy",
      "url": "https://example.com/skills/deploy/SKILL.md",
      "description": "Ship a release safely",
      "author": "Ops team",
      "license": "Apache-2.0",
      "tags": ["devops", "release"],
      "version": "1.2.0",
      "updated": "2026-11-30",
      "popularity": 412
    }
  ]
}
```

`name` (lowercase letters, digits, `.`, `_`, `-`) and `url` are required. Entries without them
are skipped. `updated` (an ISO date) and `popularity` (a non-negative integer the registry
defines, such as stars or installs) are optional.

## Browse

Search matches every word against the name, description, author and tags. Filter by source
or tag, and sort by name, **recently updated** or **most popular**. Only registries report
dates and popularity; GitHub and folder sources don't, so their skills follow by name.

## Suggestions for a workspace

Opening a workspace suggests skills that fit its stack, each with the reason, for example
"frontend/package.json depends on react". **Review** opens the same preview and security scan
as the marketplace, and nothing is installed until you press **Install** there (with user
accounts, installing needs an administrator). **Dismiss** hides a suggestion for that
workspace (project owners). Installed skills are not suggested, and nothing is shown when
nothing fits.

The stack is read from `package.json`, `tsconfig.json`, `pyproject.toml`, `requirements.txt`,
`Cargo.toml`, `go.mod`, `pom.xml`, `build.gradle(.kts)`, `composer.json`, `Gemfile`,
`Dockerfile` and Compose files, in the workspace and its immediate subfolders. No project code
or package manager is run. Matching uses the names and tags of skills listed by your sources;
nothing from the workspace is sent to them.

## Before you install

Opening a skill shows its full text, source, author, licence and version, and what the
security scan found, each finding with its severity, reason and the matching text.

## Security scan

Skills are scanned every time they are saved: install, update, create, edit, rollback and
[package](agent-packages.md) install.

| Severity | Examples | Effect |
| --- | --- | --- |
| Serious | asks agents to skip approvals or safety checks, ignore their instructions or hide things from you; sends key files away; `curl … \| sh`; `rm -rf /`; invisible text | you must confirm |
| Check | `rm -rf build`, `sudo`, force-push, network calls, `--no-verify` | shown |
| Note | shell code blocks | shown |

Confirming covers exactly the text you were shown. If the source has changed by then, you
are asked again. API clients get 409 `skill_needs_confirmation` with `error.details.digest`
and `findings`, and repeat the request with `"acknowledged": "<digest>"`.

**The scan is a warning aid, not a security boundary.** It matches patterns, so another
wording or language can get past it, and harmless text can match. Read a skill before you
install it. What protects you is your approval settings, which a skill cannot change.
See [ADR 0029](../decisions/0029-skill-security-scan.md).

Author and licence come from the skill's frontmatter (`author:`, `license:`), the registry
entry, or the GitHub repository's licence.

## Versions and updates

- GitHub skills are pinned to the commit the branch pointed at when you installed them.
  Registry skills record their `version`.
- **Pin to a version** (GitHub sources): enter a tag or commit in the preview before
  installing. A pinned skill is skipped by update checks; **Update** moves it to the latest
  and unpins it.
- **Installed → Check for updates** compares each unpinned skill with its source. **Update**
  installs the new text.
- **History** keeps the last 10 versions of a skill: one is saved before every update, edit
  or rollback. **Restore** brings one back; the version it replaces is saved too, so a
  rollback can be undone.
- Editing an installed skill makes it your own copy (source "Custom"). It no longer gets
  updates and won't be overwritten.
- A skill name can come from only one source. To switch sources, remove the installed skill
  first.
- Removing a source keeps the skills you installed from it; they just stop getting updates.

## Publish your skills

Skills you wrote or edited (source "Custom") can be published to a GitHub repository with
the account connected in **Integrations**. The token needs write access (contents) to that
repository. **Publish** commits `<folder>/<name>/SKILL.md` on the chosen branch, creating
the file or updating it. The frontmatter carries the name, description, and the original
author and licence of an edited copy. Others can then add the repository as a GitHub source.

Unmodified installed skills can't be published: they are someone else's work. Respect the
original licence when you publish an edited copy.
