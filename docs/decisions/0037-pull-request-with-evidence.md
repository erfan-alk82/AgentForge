# ADR 0037: Pull requests that carry their evidence

- **Status:** Accepted (issue #90)
- **Date:** 2026-12-24

## Context

Agents could open a pull request with approval, but the model wrote its description, so the
owner had to reconstruct what was asked, what was tested and what it cost.

## Decision

### Who writes and who sends

- AgentForge opens the pull request of a done task, from the task board. The description is
  built by code from recorded events. The model writes none of its structure.
- The person first gets a preview: repository, branches, title and the whole body. Confirming
  sends the preview's digest; the server builds the body again and refuses (409) if anything
  differs. That confirmation is the approval, and it uses the person's own GitHub token.
- A task run is asked to commit on `agentforge/<task>` (or `agentforge/spec-<id>`) and push
  it, and is not offered `github_create_pull_request`, so there is no second pull request
  without evidence. Pushing still needs approval.

### What the body says

- The spec's title and acceptance criteria, and a link to the spec file when it is on the
  pushed commit (saying so if it differs from the approved text).
- Each task: checks passed, failed, configured but not run, or none configured; the review's
  verdict and whether a different model gave it; the protected-test notices; and the end of
  the newest run's check output.
- Whether the pushed branch holds exactly the files the latest run ended with, by comparing
  git trees.
- Cost, summed over every attempt. "Cost unknown" when any price is unknown, a run was
  resumed, or an attempt was not recorded. Drafting the spec is not included.
- Anything missing is named. A task marked done by hand reads "not checked, not reviewed".

Two events carry what was not recorded before: `run.started` lists the configured checks, and
`run.evidence`, at the end of a spec run, holds usage per model and the tree of the workspace.

### Publication safety

The body may be public. Known keys, the GitHub token, provider addresses, common secret
shapes, URLs, addresses, email addresses and absolute paths are replaced. Other people's text
is escaped, output sits in a fence it cannot close, mentions and issue numbers are broken up,
and the whole body is at most 60,000 characters. Where the run belongs to a member who does
not share transcripts, verdicts appear but commands, output and review text do not.

Redaction by pattern cannot catch every secret, which is one reason a person reads the exact
text first.

### One per task or one per spec

A project setting, `pr_granularity` (migration 19), default `task`.

- Per spec, the first finished task opens the pull request and lists the others as not done.
  Publishing again from any task updates the same one. Updates are not automatic: each needs
  its own preview and approval.
- A second open pull request for the same spec is not created: the tasks' recorded address is
  checked first, and publishing is serialised per spec. After it is merged or closed, a new one
  may be opened and says which it follows.
- A branch whose open pull request belongs to other work is refused.

## Consequences

- Only tasks get these pull requests; a whole-spec "implement" run has no task and behaves as
  before.
- Follow-up runs started outside a task are not counted, though the tree comparison shows that
  the branch moved on.
- A workspace on a device runner can't be read by the server: the repository has to be typed
  in, and the files can't be compared.
