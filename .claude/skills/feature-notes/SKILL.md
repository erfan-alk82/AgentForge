---
name: feature-notes
description: Write or update a path-scoped rule in .claude/rules when a change creates knowledge the next session needs, such as files that must change together or a trap that cost time.
---

# Feature Notes

A note in `.claude/rules/<name>.md` loads by itself when someone works on a file in its `paths:`.
Use it for what the code cannot say on its own.

## Before changing a feature

- Search the notes for it (`.claude/rules`), even if you have not opened its files yet.

## When to write one

- Several files must change together, and nothing fails if one is forgotten.
- A mistake was made twice, or a trap took real time to find.
- A decision looks wrong until you know the reason.

Do not write one for what a test can enforce (write the test), what an ADR already explains (link
it), or what is obvious from the code.

## How

1. Update an existing note before you add a new one.
2. Limit `paths:` to the files it is about. A note without `paths:` loads in every session and
   costs tokens every time.
3. State the rule first, then the reason in a few words. Name real files and functions, and check
   that each one exists.
4. Keep it under about 40 lines. Remove what is no longer true.
5. Change the note in the same pull request as the feature.
6. No private data: this repository is public.
