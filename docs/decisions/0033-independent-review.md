# ADR 0033: Independent review against the spec

- **Status:** Accepted (issue #89)
- **Date:** 2026-12-24

## Context

The reviewer (ADR 0008) may run on the implementer's model, reads what it likes and allows
one revision. A worker can make its own checks pass by changing the tests.

## Decision

These apply to runs for an approved spec: a tracked task, "implement", and their resumes and
continuations. Other runs are unchanged.

### Protected acceptance tests

- When the "Write the acceptance tests" task passes, AgentForge records the files that run
  added or changed that look like tests: under `test/`, `tests/`, `__tests__/`, `spec/` or
  `e2e/`, or named `test_*`, `*_test.*`, `*.test.*`, `*.spec.*` or `conftest.py`. Other new
  files, such as stubs of the code to be written, stay editable.
- The copies are kept in AgentForge's database (the settings table, no schema change), not in
  the workspace. Once recorded, running that task again does not reopen them.
- A recorded file may only have expected-failure marks removed: pytest `xfail`, unittest
  `expectedFailure`, Vitest or Jest `.fails` / `.failing`, Rust `#[should_panic]`, and the
  imports only those need. Anything else, deleting or moving included, is a breach. After a
  passing run the record follows, so a removed mark can't be put back.
- The check is code. It reads the files and, for what was committed during the run, `HEAD`.
  It runs when a reviewer's turn comes (no model is asked), before a push or pull request,
  and at the end of every run, with or without a reviewer.
- The spec can permit changes: a `## Test changes allowed` section listing paths or patterns,
  which the owner writes by editing the spec and approving it.

### Independent review

- The reviewer gets a model other than the ones that did the work, chosen when its turn comes,
  so fallbacks and escalation (ADR 0027) count. With none connected it uses the same model
  and the timeline says so.
- Work that must stay local (`local_only`, the `local` tier), or that was all done on local
  models, is only ever reviewed locally.
- The reviewer has no tools and sees the spec, the task and the diff between the workspace at
  the start of the run and now. The diff is read with git, hooks off, bounded in size and
  labelled as untrusted data.
- If the reviewer still finds defects after the revision, or a breach remains, the run fails.
  The task returns to the tracker and its next attempt is told why.

## Limits

- On a device runner AgentForge can't read the files: the guard and the diff are skipped and
  the timeline says so. The model choice still applies.
- A folder that isn't a git repository has no diff to review.
- If no tests were recorded (the test task was marked done by hand, or "implement" did the
  whole spec in one run), nothing is protected; the timeline says so.
- The guard protects the recorded files, not everything that decides how they run: a new
  `conftest.py` or test configuration could still skip them. The reviewer sees it in the diff.
- It looks at the workspace and the current branch, not commits left on other branches.
- There is no execution sandbox yet (#19): an approved command can do anything this process
  can, including changing AgentForge's own database.
- An unreadable review still counts as approval, as before; the timeline says it was one.
