# ADR 0035: Suggest skills from the workspace's stack

- **Status:** Accepted (issue #95)
- **Date:** 2026-12-24

## Context

Skills are picked by hand, so a new project starts without the ones that obviously fit it.

## Decision

- Detection reads a fixed list of manifest files in the workspace root and its immediate
  subfolders (20 at most), 200 KB each, through the workspace path checks. It runs nothing.
  File content is only compared with a fixed table of dependency names.
- A skill is suggested when a detected technology is a whole word of its name or tags.
  Descriptions are not searched: they mention too much. At most 3 per technology and 8 in all.
- Only listings of configured sources are used, and matching is local. When nothing is
  detected, the sources are not contacted.
- Suggestions install nothing. The user reviews and installs through the existing
  marketplace endpoints, so the security scan (ADR 0029), commit recording and roles apply
  unchanged.
- Dismissals are kept per workspace in the existing settings table. No schema change.
- Suggestions are a separate request, so a slow or unreachable source never delays opening
  a workspace.

## Limits

- A skill whose name and tags don't name its technology is not found.
- Manifests deeper than one folder are not read.
