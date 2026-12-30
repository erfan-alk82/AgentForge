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

## Added later

- **Updating a branch** merges the base and pushes; no rebase, no force-push. Conflicts are found
  without touching the folder; only when the person asks for an agent is the merge started there.
  The finish preview refuses leftover conflict markers and commits the merge.
- **Reviewing any pull request** is one model call over the diff as GitHub returns it, without
  tools or a checkout, so code from a fork cannot run. The draft is edited and posted by a person as
  a `COMMENT` review, once per head commit; needs the `comment` action.
- **Resolved state** is read with GitHub's GraphQL API, which REST lacks. Where it cannot be read,
  threads are shown without it.
- **Replies** are taken from `REPLY <thread>:` lines of the follow-up's answer and filled into the
  fields; nothing is sent without the preview.

Not included: a multi-step reviewer team, and reading files a diff leaves out.
