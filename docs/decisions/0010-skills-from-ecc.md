# ADR 0010: Skills, with the ECC catalogue as the source

- **Status:** Accepted
- **Date:** 2026-12-07

## Context

Users want to add reusable know-how ("skills") to tasks and to agents, using
the catalogue behind [ecc.tools](https://ecc.tools). ECC publishes its skills
as `skills/<name>/SKILL.md` (YAML frontmatter with `name` and `description`,
Markdown body) in the MIT-licensed GitHub repository `affaan-m/ECC`. ecc.tools
itself offers no catalogue API.

## Decision

- The catalogue is read from GitHub: the contents API lists the skill folders
  (cached for an hour; a connected GitHub token raises the rate limit), and the
  raw `SKILL.md` is fetched when a user opens or installs one. The repository
  and ref are configurable (`AGENTFORGE_SKILLS_REPO`, `AGENTFORGE_SKILLS_REF`).
- Installing copies the skill into SQLite. Runs never fetch anything, so they
  work offline and cannot change under the user.
- Users can write custom skills; editing a catalogue skill makes it a custom copy.
- How runs use skills:
  - **Task skills** (chosen in New task) are pasted into every agent's brief,
    bounded to 8,000 characters each and 24,000 in total.
  - **Agent skills** (defaults on an agent) are only listed by name and
    description; the agent loads one with the read-only `read_skill` tool when
    it fits. This keeps prompts small, which matters for local models.
- Skill text is guidance. It is never executed, and prompts state that it
  cannot override safety rules or approvals. Names are validated before they
  are used in URLs.

## Consequences

- No new dependency (frontmatter is parsed with a small line parser).
- Skill bodies are third-party text in the prompt; approval gates remain the
  safety control for anything a skill suggests doing.
- Catalogue skills do not auto-update; reinstall to get a newer version.
