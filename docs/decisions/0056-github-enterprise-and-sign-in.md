# ADR 0056: GitHub Enterprise Server, and how to sign in

- **Status:** Accepted
- **Date:** 2026-12-29
- **Issue:** [#203](https://github.com/erfan-alk82/AgentForge/issues/203), part of [#201](https://github.com/erfan-alk82/AgentForge/issues/201)

## Decision

- **One address** (`AGENTFORGE_GITHUB_URL`, `https://` only) sets the API, git and link hosts.
- **A private certificate authority** can be added for GitHub only. Certificate checks are never
  switched off.
- **Personal access tokens stay the way to connect.** A GitHub App needs its own registration per
  installation and a reachable callback for the manifest flow, and device sign-in needs a client id
  that a self-hosted program doesn't have. Both are left for later rather than half built, and
  neither could be tried against real GitHub in this work.

## Consequences

The address is per installation, so one installation talks to one GitHub. Skill sources and skill
publishing still build github.com links.

Not included: GitHub App, device sign-in, several connections chosen per repository, revoking a
token on GitHub, and the security review the issue asks for.
