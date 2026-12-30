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

## Added later

- **GitHub App through the manifest flow.** The browser posts the manifest to GitHub and returns
  with a one-time code, exchanged for the app's id and private key; the key is stored sealed
  (ADR 0018). GitHub's documentation does not say whether a `localhost` redirect is accepted; it
  is a redirect in the person's own browser, so it should work, but this was not tried against
  GitHub. No webhook is registered.
- **Installation tokens** are asked for when needed, kept in memory and never stored. A withdrawn
  app is refused; it never falls back to another account.
- **Device sign-in is not built.** It needs a client id. AgentForge has none to share, so each
  installation would have to register an app and switch device flow on by hand; the manifest flow
  already gives that installation an app with fewer steps.
- **Several connections** belong to the signed-in person and are chosen per repository. API calls
  pick the token from the repository in the path, or from the repository the call is about
  (GraphQL, issue search). Each git command gets one header, with the token of the repository in
  the folder's remote, however it is spelled; if that can't be told and several connections exist,
  it gets none.
- **No falling back.** A removed connection, or one GitHub refuses, leaves its repositories
  without access until the person chooses again.
- **Revoking:** disconnecting an app connection revokes its current token. When the last
  connection through the app goes, the app's private key is deleted here; **Forget app** removes it
  at any time. A personal token, and the app itself, can only be deleted on GitHub.
- **Disabled users** keep their stored connections, sealed, as they keep their other keys; they
  can't sign in, and background work skips them. Users can't be removed.

Not included: choosing a connection for repository search and for `Connect repository`, which use
the default connection.
