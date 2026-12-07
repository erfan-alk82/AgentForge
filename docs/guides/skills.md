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
      "version": "1.2.0"
    }
  ]
}
```

`name` (lowercase letters, digits, `.`, `_`, `-`) and `url` are required. Entries without them
are skipped.

## Before you install

Opening a skill shows its full text, source, author, licence and version. It also shows
warnings when the text contains shell commands, mentions risky commands (`rm -rf`,
force-push, `sudo`, piping a download into a shell) or asks agents to download from the
internet. These warnings are informational. Commands an agent proposes still follow your
approval settings, and risky ones always ask.

Author and licence come from the skill's frontmatter (`author:`, `license:`), the registry
entry, or the GitHub repository's licence.

## Versions and updates

- GitHub skills are pinned to the commit the branch pointed at when you installed them.
  Registry skills record their `version`.
- **Installed → Check for updates** compares each skill with its source. **Update** installs
  the new text.
- Editing an installed skill makes it your own copy (source "Custom"). It no longer gets
  updates and won't be overwritten.
- A skill name can come from only one source. To switch sources, remove the installed skill
  first.
- Removing a source keeps the skills you installed from it; they just stop getting updates.

Not yet: rolling back to an earlier version and publishing your skills to a repository
(tracked in [#30](https://github.com/erfan-alk82/AgentForge/issues/30)).
