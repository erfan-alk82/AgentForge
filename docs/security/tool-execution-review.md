# Security review: tool execution (#25)

Scope: file tools, command execution, approvals and Auto mode, GitHub actions, uploads,
and workflow delegation, plus a read of the Rust crate for `unsafe`.

This was a code review with regression tests, done with an AI assistant. It is not the
independent third-party review or a penetration test; that is still worth doing before 1.0.

## Fixed

Each has a regression test in `backend/tests/test_security_review.py`.

| ID | Severity | Finding | Fix |
| --- | --- | --- | --- |
| F1 | Critical | With file edits on **Auto**, an agent (or a prompt injection) could write `.git/config`, a git hook or `.vscode/tasks.json` without approval and so get commands executed. | Changes inside `.git`, `.husky` and `.vscode` always ask, checked on the resolved path. |
| F2 | Critical | The workspace overview runs `git status` in the folder. A `core.fsmonitor` value in that folder's `.git/config` was executed just by opening the page. | AgentForge's read-only git calls run with `core.fsmonitor=false`. |
| F3 | High | `git_push` and `git_clone` put the GitHub token in git's environment, which repository hooks inherit. An approved push could leak the token to a `pre-push` hook. | Authenticated git runs with hooks and fsmonitor disabled. |
| F4 | High | Task uploads are saved under `.agentforge/`. If that name was a symlink or junction, files were written outside the workspace. | The destination is resolved and checked before anything is created. |
| F5 | High | The approvals inbox matched a request to its diff by tool-call id alone. Parallel agents can reuse ids, so the user could be shown one agent's diff while approving another agent's action. | Requests are matched by workflow node and call id. |
| F6 | Medium | Several destructive commands did not count as risky with commands on **Auto**, e.g. `rm --recursive`, `find -delete`, `ri -Recurse`, `-EncodedCommand`. | Added to the risky-command patterns. |

## Hardened later

Shell commands on Auto now get the protections of the file tools and ask when they are not
understood (#98, [ADR 0030](../decisions/0030-auto-mode-shell-commands.md)). This is a safety
net, not a sandbox. Tests are in `backend/tests/test_shell_guard.py`.

Timeout and cancel now stop a command together with what it started (#19,
[ADR 0039](../decisions/0039-command-isolation.md)). This is cleanup, not isolation. Tests are
in `backend/tests/test_process_tree.py`.

## Open

To be tracked as issues. None lets an agent act without approval in the default
(**Ask**) configuration.

| ID | Severity | Finding | Suggested direction |
| --- | --- | --- | --- |
| O1 | Medium | **Commands on Auto are equivalent to full access as your user.** Auto now runs only commands it understands (#98, ADR 0030), but tests and scripts still run whatever code they contain. | Offer a container or OS sandbox for Auto; the options and order are in ADR 0039. |
| O2 | Medium | Commands and MCP servers inherit the backend's whole environment, including any API keys exported there. | Pass an allowlisted environment. Needs a compatibility decision. |
| O3 | Medium | Approval diffs are cut at 400 lines. A change after the cut is approved unseen. | Show the number of hidden lines prominently and offer the full diff. |
| O4 | Medium | `git status` can still run clean/smudge filters configured in a repository. | Run overview git commands with filter drivers disabled or skip status for untrusted folders. |
| O5 | Low | `search_files` accepts model-written regular expressions; the Python engine has no timeout, so a pathological pattern can stall a task. | Time-box the search. The Rust engine is not affected (linear-time regex). |
| O6 | Low | Skill registries are fetched from user-configured URLs, including plain HTTP and private addresses. | Require HTTPS and refuse private addresses by default. |
| O7 | Low | Read-only GitHub tools use the connected token without approval, so injected text can make an agent read private repositories the token can see. | Scope reads to the workspace's own remote, or ask for other repositories. |

## Checked, no finding

- Path traversal in file tools: paths are resolved (including symlinks) before the
  workspace check.
- Search and file scanning skip symlinks in both the Python and Rust engines.
- Delegated planners and reviewers get the same read-only tool filter as in a direct run.
- The GitHub token is not placed in prompts, command arguments or remote URLs.

## Rust

`rust/agentforge-core/src` contains no `unsafe` blocks. Python/Rust parity is covered by
the existing parity tests (they run when the extension is installed).

Fuzz targets for search and scanning live in `rust/agentforge-core/fuzz/`:

```sh
cargo install cargo-fuzz
cd rust/agentforge-core
cargo +nightly fuzz run search -- -max_total_time=120
cargo +nightly fuzz run scan -- -max_total_time=120
```

## Skill text (#96)

Skills are scanned before they are saved, and serious findings need a confirmation bound to
the reviewed content (ADR 0029). This is a warning aid for people, **not a security
boundary**: pattern matching cannot recognise every harmful instruction.
