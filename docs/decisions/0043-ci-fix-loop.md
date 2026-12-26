# ADR 0043: Reading CI back and fixing failures

- **Status:** Accepted (issue #93)
- **Date:** 2026-12-26

## Context

After a pull request was opened (ADR 0037), a failing check was noticed only when a person
looked.

## Decision

### Off by default

A project setting, `ci_fix_attempts` (0 to 5, default 0, migration 21). At 0 nothing is
watched. Above 0, publishing or updating a pull request starts watching its commit, and the
task shows the state of the checks.

### Reading checks

`pr_checks.read_checks` reads a commit's check runs and commit statuses and classifies them:
passed, failed, pending, not run or none. It only reads, so that a merge policy (#91) can use
it. Cancelled, stale and startup-failure runs, those waiting on a person, and Actions jobs that
failed without executing a step (no runner) are "not run": they say nothing about the code.

### Fixing

- Nothing starts until every check has finished.
- A fix is an ordinary team run for the approved spec, on the pull request's branch: the same
  permissions and approvals, command rules, protected tests, spec gate and checks. Pushing
  needs the approval it needs today. Nothing merges.
- It runs as the person who published, with their GitHub token, and only while they may run
  tasks in the project. Its cost counts towards the task's pull request.
- The task stays done: a failed fix does not reopen it or block the tasks after it.
- The failing output (summary, annotations, the log up to its last error) is redacted as a
  pull request body is, cut to length, fenced, and labelled as data and not instructions. A
  label is not a safeguard; the safeguards are the ones above.

### When it stops

Only the commit AgentForge checked and published, or one a fix run pushed itself (its own
`git_push` succeeded and the branch's commit is the pull request's head), is acted on. It is
handed to the owner when: somebody else pushed; the published branch differs from what was
checked; the local branch differs; the task's worktree (ADR 0042), or the workspace when the task
has none, has uncommitted changes; the push was
declined; the run was cancelled; the attempts are used up; no check appears within 30 minutes;
or checks don't finish within a day. A closed or merged pull request ends it.

### Polling and restarts

A loop in the server looks at due pull requests, from every 30 seconds up to every 10 minutes
while nothing changes, and pauses as long as GitHub's rate limit asks. The state is in the
`ci_watches` table. A fix is claimed and counted atomically before its run is created, so a
restart in between hands over instead of starting a second one.

## Consequences

- Turning the setting on does not pick up pull requests already open: publish again.
- A task that ran on a device runner is watched but not fixed.
- The server must be running; there are no webhooks.
- The token needs to read checks and Actions logs. Without that, the reason shows on the task.
