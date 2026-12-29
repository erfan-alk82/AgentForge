# ADR 0055: Working on review comments

- **Status:** Accepted
- **Date:** 2026-12-29
- **Extends:** [ADR 0054](0054-finish-an-issue-task.md)
- **Issue:** [#206](https://github.com/erfan-alk82/AgentForge/issues/206), part of [#201](https://github.com/erfan-alk82/AgentForge/issues/201)

## Decision

- **Only pull requests AgentForge opened from an issue task**, so no code from a fork is fetched or
  run here.
- **Threads are offered**; those by people with write access are preselected, others are shown
  unchecked. Comment text is a bounded, labelled, untrusted block.
- **The follow-up** is a continuation with the same permissions and checks, on the same branch.
- **Pushing and replying** go through the same preview as ADR 0054. Each reply carries a hidden
  marker and is sent once. The pushed commit is recorded at once, so a retry after a failed reply is
  not mistaken for someone else's push. Threads are never resolved by AgentForge.
- **A branch someone else pushed to** (or a closed pull request) is handed back: no follow-up and
  no push.

Not included: resolved state (GitHub's REST API does not report it), updating the branch from the
base and resolving conflicts, running a reviewer agent on any pull request, and drafting replies
automatically (the agent's answer is shown; the person writes what is sent).
