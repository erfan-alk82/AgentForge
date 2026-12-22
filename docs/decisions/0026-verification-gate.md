# ADR 0026: Verification gate

- **Status:** Accepted (issue #83)
- **Date:** 2026-12-22

## Decision

- A project may name a test command and a lint command (owner only).
- An agent that changed something cannot finish its step, and so never reaches a reviewer,
  until both pass. The failure goes back to it twice; after that the task fails and a tracked
  task becomes available again.
- A push or a pull request (the GitHub tools, `git push`, `gh pr create`) runs the checks
  first and is refused if they fail.
- Each check is an ordinary command call: it follows the task's command approval setting,
  runs on the runner when the task does, and its output stays in the timeline as evidence.
- Throwaway prototypes are not checked. Acceptance tests written ahead of the work are marked
  as expected failures until the task that satisfies them removes the mark.

## Limits

- **There is no execution sandbox yet (#19).** The commands run code the agents wrote, with the
  same access as `run_command`; approval is the safeguard.
- Recognising a push by its shell command covers the usual spellings, not every one.
- A person marking a tracked task done by hand is their own decision and is not checked.
- A check is bounded by the command timeout.
