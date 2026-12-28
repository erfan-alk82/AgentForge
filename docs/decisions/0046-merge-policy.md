# ADR 0046: Merge policy per project

Status: accepted (#91)

## Context

Whether a verified change may merge without a person is the project owner's decision.

## Decision

- `manual` is the default. `low_risk` is set by a project owner only.
- With `low_risk`, the watcher of ADR 0043 merges a pull request only when all of these hold:
  AgentForge published the commit and it holds exactly the files its run ended with; every check
  passed (no checks is not green); no CI fix was needed; GitHub reports it mergeable and it is
  not a draft; at most 10 files and 200 changed lines; nothing removed or renamed; no protected
  path.
- A built-in list of protected paths (CI, hooks, dependency files, containers, scripts,
  migrations, access control) can be extended but not reduced.
- The merge names the commit, so a later push makes GitHub refuse it. An audit entry is written
  before the merge and another with the outcome.
- It acts with the publisher's GitHub token and role; GitHub's branch protection still applies.

## Consequences

"Low-risk" is a rule about size and paths, not a proof that a change is harmless. A project that
needs review by a person keeps `manual` or protects more paths.
