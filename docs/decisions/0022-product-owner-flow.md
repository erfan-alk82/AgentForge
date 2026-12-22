# ADR 0022: From request to specification

- **Status:** Accepted (issue #75)
- **Date:** 2026-12-22

## Context

The planner starts from the task text as written, so unclear rules are guessed.

## Decision

- A **spec** is a project record that starts from a request. The product owner's model (or the
  chosen provider) is asked what is missing and replies with questions; nothing is planned
  while questions are open.
- At most 3 rounds of at most 5 questions. After that, or when the model returns an empty
  list, the spec says "no open questions". A reply that can't be parsed is an error, never
  "no questions".
- Answers are stored and written into the spec document.
- These are single completions without tools, so they read and change nothing.
