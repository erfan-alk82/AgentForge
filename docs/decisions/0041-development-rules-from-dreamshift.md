# ADR 0041: Development rules adapted from DreamShift

- **Status:** Accepted
- **Date:** 2026-12-24

## Context

[DreamShift](https://github.com/dreamshiftdev/dreamshift) (MIT) is an app for background coding
agents. It keeps 144 rules in `.claude/rules`, almost all of which load only when a file they name
is touched, and one skill. We reviewed them at commit `61bd9ae`. AgentForge had three short rules,
loaded in every session, and none for tests, storage, prompts or API contracts.

## Decision

Adapt the practices that apply here, in our own words and with our own file names. Nothing is
copied verbatim and no code is taken.

| Ours | Based on DreamShift's |
|---|---|
| `rules/tests.md` | `test-waits`, and tests that check a whole set |
| `rules/storage.md` | one note per feature that lists what changes together |
| `rules/agent-text.md` | `prompts`, `overlap`, `approval-requests`, `done-means-shipped` |
| `rules/contracts.md` | `chat-items`, `secrets`, `webhooks`, and the rule that renames keep working |
| `rules/frontend.md` | `loading-skeletons`, `design-system`, `stay-put` |
| `rules/dependencies.md` | the supply-chain rule in its `CLAUDE.md` |
| `skills/feature-notes` | how it writes and scopes its rules |
| `skills/merge-round` | "Merge rounds" in its team profile |

`python.md` and `rust.md` now load only with Python and Rust files. `general.md` gained three lines.

Not adopted:

- Most rules describe DreamShift's own iPhone, Android, desktop, messenger, browser and server code.
- `ui-walkthrough`, its only skill, records videos and needs Playwright, Chromium and ffmpeg.
  `browser-qa` covers checking the interface.
- Merging and deploying without asking: here the owner decides.
- Its hooks run code on every contributor's machine, which needs a decision of its own.

## Consequences

- Sessions load fewer general rules, and more specific ones where they matter.
- Rules name files, so a rename must update them.
- Existing GitHub Actions still use version tags. The rule covers new ones only.
