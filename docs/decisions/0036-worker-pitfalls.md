# ADR 0036: Worker pitfalls recorded per project

- **Status:** Accepted (issue #97)
- **Date:** 2026-12-24

## Decision

- After a task completes or fails, the failed project checks (ADR 0026) are read from its
  saved events. The agent loop is unchanged.
- Two failures are the same when the same check (`test` or `lint`) printed the same set of
  error lines. A line counts when it names a failure (error, fail, exception, assert, panic,
  timeout and the like). Paths, line numbers, timings, timestamps and ids are taken out.
  Totals and headings are dropped. Output with no such line is never matched.
- A second occurrence, in the same task or among the workspace's last 30 tasks, proposes a
  `mistake` memory item. Each fix round is an attempt, so it counts.
- The item waits on the Memory page like any proposal. Only confirmed ones reach briefs: up
  to 5, newest first, added to what recall already chose.
- The item's source reference holds the signature, so a pitfall is proposed once. A discarded
  item is kept as deleted and still counts. There is no schema change.
- No model is called. A refused check does not count. An error while looking for pitfalls is
  logged and never changes the task's outcome.
- Output is untrusted: it is bounded, credential-like strings are masked, and the item says it
  is a log, not instructions.

## Why the whole set of lines

Matching single lines would merge unrelated failures that share a generic line. Matching the
set misses some repeats (one more broken test makes a new signature), which is the cheaper
mistake: a person has to review every suggestion.

## Limits

- "Per project" means per workspace within a project, as memory is filed.
- Failures the worker causes outside the project's checks are not looked at.
- Masking is pattern-based and can miss a secret a command prints in an unusual form.
- Removing an item for good (`purge`) also forgets that it was proposed.
