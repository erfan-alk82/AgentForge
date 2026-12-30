# Changelog

All notable changes to AgentForge will be documented here.

This project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- AgentForge Desktop preview for Windows, macOS and Linux bundles the React UI and Python service, with a workspace picker, database export, approval notifications and tray controls (#5).

- Tasks from issues without a specification, planning an issue with the product owner, a size suggestion, several issues onto the task board in "blocked by" order, and an issue's tasks on its panel (#204).
- One commit per task step as a choice, saying on an issue that work started, the state of checks, review and merge on a task and its issue, and cleanup after the merge (#205).
- Update a pull request's branch from its base (with an agent for conflicts), review any pull request of a connected repository, drafted replies and resolved threads (#206).
- A GitHub App through GitHub's manifest flow, and several connections chosen per repository (#203).
- Optional webhooks, conditional requests, label tasks that only go onto the board, a token budget and one progress comment, and importing a milestone or epic (#207).

### Changed

- The Integrations page says what a token needs and when it ends, replaces it without disconnecting, and lists each repository with its state. A repository's page explains what a missing right stops and shows the default behind every empty setting; unsaved edits are kept.
- **Specs** shows each spec as a readable document with its four steps and the next thing to do on top. The project's tasks have their own tab, as a board that can show one spec.

### Fixed

- Integrations no longer runs off the side of a phone screen, and says so when the GitHub connection or the repositories can't be loaded.
- Specs: a workspace without git is explained before the questions instead of failing after them.
- Specs: approving a spec whose file was changed elsewhere now shows the changed text.
- Specs: unsent answers, notes and edits are kept when you leave the page.

## [1.2.0] - 2026-12-29

### Added

- A package can name the MCP servers it needs; the import lists what is missing, and a changed skill has its own line (#197).
- Per repository: default agent, workflow and model tier, test and lint commands, following its pull request template, and a page of its own (#202).

### Changed
- With a repository connected, `git push` in a command is refused; agents push with `git_push` (#202).

### Changed

- Issues, finishing a task, review comments, continuing a task, paused tasks, issues in a new task, agent tests and packages have clearer screens on desktop and phones: every load can be tried again, errors sit at their field, and buttons say what they do.
- Paused tasks show as **Paused**, not **Failed**, and can be continued from Approvals.

### Fixed

- Issues no longer shows the issues of the repository you just left, or a blank page while loading.
- Emptying a number in the pause or label settings no longer saves 0.
- A long issue title no longer makes a task page wider than a phone.
- A finished task no longer offers to open a second pull request while its state is unknown, and says when it can't be loaded.
- Closing a side panel gives keyboard focus back to the button that opened it.
- Adding an issue twice, or a sixth one, is explained instead of ignored.

## [1.1.0] - 2026-12-29

### Added
- Start a task from a labelled issue, off by default: only labels from people with write access, with a daily limit (#207, ADR 0057).
- GitHub Enterprise Server: one address for the API, git and links, with an optional private certificate authority (#203, ADR 0056).
- Address review comments on a task's pull request: a follow-up on the same branch, then a previewed push and replies, each sent once (#206, ADR 0055).
- Commit, push and open the pull request of a finished issue task after one preview; it closes or refers to the issue, and trying again never duplicates anything (#205, ADR 0054).
- Browse the issues of connected repositories and start a task from one; the agent gets its text as untrusted context, and you see when it changed since (#204, ADR 0053).
- Connect repositories to a project, see what your token may do in each, and set base branch, branch and commit style, pull request labels and reviewers, what agents may do and CI settings, per repository or for the project (#202, ADR 0052).
- A task that a person or time can fix (quota, sign-in, outage, budget, step limit) is paused and listed with the approvals; you can pause by hand, and a project can let tasks continue by themselves (#200, ADR 0051).
- Single-agent tasks can continue too, and the agent that stopped keeps its conversation; a call whose outcome is unknown is never repeated without asking (#199, ADR 0050).
- A failed or cancelled team task can continue after its last finished step, with another model, a higher step limit or an extra instruction; runs now say why they stopped (#198, ADR 0049).
- Packages show what an update changes and never overwrite your edits without asking; import only some agents or workflows, pick models, go back a version, look for updates, edit and run an agent's tests, and duplicate agents and workflows (#197).
- Export a single agent or a workflow with its agents and skills, from where you see it or with `agentforge packages export`. A dialog shows what is inside, what does not travel and what looks private (#196).

## [1.0.0] - 2026-12-28

The first stable release. The compatibility policy in `docs/guides/compatibility.md` applies from here.

### Changed

- The licence is MIT everywhere. The backend and Rust package files wrongly said Apache-2.0.
- Versions follow the commits on `main`, and every stable version gets a `vX.Y.Z` tag (`docs/releasing.md`).
- Long names, paths and model IDs wrap or shorten instead of pushing a page sideways, on every page and in dialogs, from phone to desktop. A connection named after its model shows that name once, capability chips and form sections line up, and files are picked with the app's own buttons.
- **A tracked task in a git repository now works in its own git worktree and branch**, so its changes are not in your folder until you merge that branch. Tasks that may change the same files, or whose files the plan doesn't name, wait for each other. A finished task's copy is removed once its work is merged, or from the task board; uncommitted or unpushed work is deleted only if the owner confirms. Database migration 20 (#86, ADR 0042).
- A page that fails to draw no longer blanks the app, lost connections and event streams recover by themselves, stale data is marked, and long names wrap. A task can no longer be started twice with Ctrl+Enter, and removing a deny rule asks first.
- Forms ask before discarding what you typed, errors appear at their field and take focus, tabs work with the arrow keys, and stopping a task or rejecting several actions asks first.
- Documentation: a user guide, API, Rust and contributor guides, and tested example workflows
  and skills; outdated statements about the repository layout and LangGraph are corrected (#26).
- Specs has a proper layout: a list of specs with their status beside the one you are working on, a board of project tasks in groups, and specs waiting for sign-off stand out on Approvals.
- Settings is grouped into New tasks, Project and Account. Project forms use the app's own dropdowns and save only when something changed.
- Releasing a held task, removing a project member, discarding a prototype and discarding a proposed memory now ask first.
- New layout: a collapsible sidebar with grouped navigation, a header with breadcrumbs and a **Jump to** search (Ctrl+K), task details beside the timeline, Monitoring and AI providers in two columns on wide screens.
- Consistent controls across the app: copy buttons on paths, IDs, commands and tool output, clearable search fields, show/hide on key and token fields, and attachments with previews. A file that can't be read is now reported and can be retried.
- Destructive actions ask in the app's own confirmation dialog, and confirm with a short message when they are done. Pages that fail to load offer **Try again**, loading pages show placeholders, and a banner appears while the backend can't be reached. Monitoring links to waiting approvals and to starting a task.
- Redesigned the interface: a new visual identity for light and dark themes, a dark navigation rail, clearer approval prompts, and fixes for short windows (the run list no longer collapses), small screens and touch targets. The browser tab now shows the current page.

### Security
- Text that looks like a credential is masked before it is saved to memory or recorded to projectmem (#94).
- A command that times out or is cancelled is now stopped together with everything it started. This is cleanup, not a sandbox: status, Monitoring and `agentforge doctor` say commands have none (#19, ADR 0039).
- Project owners can set allow and deny rules for shell commands (deny always wins; allow never overrides the task's settings or protected folders), and every change or command an agent asks for is kept in an append-only audit log with its decision, result and duration, secrets redacted, shown on Monitoring and exportable as CSV or JSON. Database migration 18 (#17, ADR 0034).
- With commands on **Auto**, a shell command now runs without asking only when it is understood and stays inside the workspace. Commands get the same protections as the file tools: protected folders always ask, writing files follows the file-change setting and recorded decisions, and `git push` follows the GitHub setting. Expect more approval prompts for unfamiliar programs, installs, deletions and formatters that rewrite files (#98, ADR 0030).
- Changes to `.git`, `.husky` and `.vscode` always ask for approval, even with file edits on Auto; git run by AgentForge no longer executes a repository's fsmonitor program, and authenticated git no longer runs repository hooks. See `docs/security/tool-execution-review.md` (#25).

### Added
- Pluggable workers: a task can be done by an external coding-agent CLI that the server operator enabled. Starting it always asks, its result must pass the same checks, and it is not sandboxed (#87, ADR 0048).
- A supported platform matrix. CI now also covers Python 3.11 and 3.13, Linux arm64, macOS and Node 24, and checks Rust parity on each platform. Node 20, past its end of life, is no longer listed (#23).
- Deploy after a merge: an optional command or webhook per project, approved by an owner unless the project deploys automatically, with a record of what was deployed and a rollback. Database migration 24 (#92, ADR 0047).
- A merge policy per project. The default stays manual. With **low-risk** chosen by the owner, a small published change with green checks is merged and written to the audit log; protected paths always wait for you. Database migration 23 (#91, ADR 0046).
- A stable contract for the HTTP API, environment variables and the Rust extension, with a deprecation policy. A test fails when a change would break the released API (#24, ADR 0045).
- A terminal client: `agentforge run`, `runs`, `chat`, `providers`, `agents`, `workflows`, `skills`, `workspaces` and `settings permissions`, against a running server or with `--local`, with `--json` and exit codes. `events.json` takes `after` (#4).
- `agentforge doctor` now checks Python, the data folder, workspace roots, each provider (with latency), the GitHub connection, the Rust engine and container mode, not only the database. `--json` for scripts; `--model-call` for a real model request. It exits non-zero when a check fails (#6).
- Team memory: share a confirmed memory with the project and agents use it in every folder of that project, also on other devices using the same database. Nothing is shared automatically. The projectmem log is shared by committing it. Database migration 22 (#94, ADR 0044).
- A project's test and lint commands must pass before a change is done or published (#83, ADR 0026).
- The product owner routes each task to a model tier by the files it touches, and says why (#82, ADR 0025).
- Model tiers: agents and tasks ask for `local`, `economy`, `mid` or `strong`, and each project chooses which model serves them (#81, ADR 0024).
- Atomic task claims with a lease, so two devices never start the same task (#80).
- Escalation on failed verification: an agent on a model tier that fails the project's checks
  twice is retried on the next tier up, and the timeline says why (#84). Local work never
  leaves the machine, and a `local` tier agent's fallbacks are now limited to local models.
- Fixed: a model tier could give a `local_only` agent, or `local` tier work, a remote model.
  A remote provider mapped to the tier is now passed over, and without a local one the task
  does not start.
- Routing telemetry: Monitoring shows which model tier succeeded for which kind of task, with
  attempts and cost per completed task, and suggests better default tiers to the owner (#85).
- An on-demand evaluation harness: `python -m agentforge.evals` replays a fixed set of small tasks
  on the models you list and compares success, cost and time per tier (#99).
- A project task tracker with dependencies and a ready queue (#79, ADR 0023).
- Owner sign-off before work starts on a spec; editing the spec reopens it (#78).
- The spec and plan are committed to `docs/specs/` and versioned; acceptance tests come first (#77).
- Optional throwaway prototype on its own branch; your reaction feeds the spec and the branch is discarded (#76).
- A long run no longer overflows the model's context window or forgets its task: without a limit of its own, an agent's limit follows the window when it is known, older history is summarized (the task, the specification and the latest step are kept) and the timeline says so. `Summarize older history` can also be chosen with your own limit (#88, ADR 0028).
- Tasks for an approved spec are reviewed by a different model when one is connected, which sees only the spec, the task and the diff. The recorded acceptance tests are protected by code: changing them (beyond removing an expected-failure mark) is rejected automatically, and a rejected task goes back with the findings (#89, ADR 0033).
- A finished task can open its pull request from the task board, with a description written from recorded evidence: the spec's criteria, check results and output, the review verdict and the cost. You read the exact text before it is sent. A project chooses one pull request per task or per spec (#90, ADR 0037).
- AgentForge can watch the checks of a pull request it opened and show them on the task. When a check fails, a worker gets the output and tries a fix, up to the number of attempts the project allows (off by default); the fix needs the same approvals as any work, and nothing is merged (#93, ADR 0043).
- Specs: the product owner asks clarifying questions before anything is planned (#75, ADR 0022).
- A product-owner agent per project that plans and accepts every task, with a template and package (#74, ADR 0021).
- Live updates across devices with catch-up after reconnecting; chats and task transcripts are private unless the project shares them (#73, ADR 0020).
- Skills are scanned before they are saved (install, update, create, edit, rollback and packages). Serious findings, such as asking agents to skip approvals, are refused until you confirm that exact content; API clients now get 409 `skill_needs_confirmation` for them (#96, ADR 0029).
- Opening a workspace suggests skills that fit its stack, read from manifests such as `package.json` and `pyproject.toml`, from your configured sources. Nothing is installed until you review and confirm it (#95, ADR 0035).
- Settings can export a project to one JSON file without credentials, import such a file as copies (all or nothing), and delete old task timelines, tasks and chats after a number of days. Retention is off until you turn it on (part of #27, ADR 0040).
- Admins can back up the SQLite database from Settings, at once or on a schedule, and owners can delete everything in a project (admins: in the installation) after seeing the counts and typing its name. Accounts, the audit log, backups and your folders stay (#27, ADR 0040).
- Device runners: `agentforge runner` lets a task work in a checkout on your own computer while the server keeps models, keys and approvals (#72, ADR 0019).
- Saved API keys and tokens are encrypted, and each user's keys are private until shared (#71, ADR 0018). Back up the key apart from the database.
- Projects with owner, member and viewer roles, per-project data and permissions, and an audit log (#70, ADR 0017).
- API authentication: every route except the health check needs credentials. `local` mode uses a per-launch token the UI's own server attaches; `users` mode has accounts, sign-in sessions and `agentforge users` (#69, ADR 0016). **Scripts that call the API directly now need the token** from `<data dir>/auth-token`.
- When the project's test or lint command fails the same way twice, a pitfall is proposed on the Memory page; confirmed ones go into later briefs for the workspace (#97, ADR 0036).
- CI runs the backend tests on PostgreSQL 14 and 17 as well as SQLite, so a change that works on one database and breaks the other fails the build (#68).
- `agentforge migrate-to-postgres` copies an existing SQLite install into an empty PostgreSQL database: backup first, `--dry-run`, one transaction so a failed copy can simply be run again, and a row-count check per table before it commits (#67).
- The memory graph now stores its items, links and history through the storage contract, so it works on SQLite and PostgreSQL alike; ranking and the Python/Rust parity tests are unchanged (#66).
- `AGENTFORGE_DATABASE_URL` picks the database: unset keeps the SQLite file, a `postgresql://` URL uses a local or hosted PostgreSQL (TLS by default for remote servers). Checked at startup with actionable errors, the password is never logged or sent to the browser, and the new `agentforge doctor` command reports on the database (#65).
- PostgreSQL backend for a shared database, with versioned forward-only migrations (`schema_migrations`) replacing the ad-hoc column upgrades. Optional driver, an optional `postgres` Compose profile, and `docs/guides/database.md`. Existing SQLite installs upgrade in place (#64, ADR 0015).
- Storage contract (`StorageBackend`) that services depend on instead of the SQLite class, shared behaviour tests for every backend, and ADR 0015 choosing the data layer for a shared PostgreSQL database. No change for existing installs (#63).
- projectmem integration: per-workspace project memory over MCP, `{workspace}` in MCP server settings, read-only MCP tools for planners and reviewers, and warnings in approval prompts (#51, ADR 0014).
- Model settings per agent: temperature, max output tokens, context limit with a truncation strategy, reasoning effort, and a test prompt (#21).
- Provider health on the AI providers page, a fallback order per agent, and a circuit breaker that pauses a provider after repeated outages. Agents that require a local model never fall back to a remote one (#14).
- Agent packages: share agents with their skills, workflows and evaluation tests; review before installing; SSH-signed packages (#29).
- `agentforge backup` and `agentforge restore`, an automatic backup before database migrations, and prebuilt wheels for the optional Rust extension (#22).
- Release process, compatibility policy and signed build attestations for releases (#28).
- Team tasks survive a restart: they save a checkpoint after every finished agent and plan step, and an interrupted task shows **Resume**, which continues after the last finished step (approvals that were waiting are asked again). `POST /api/v1/runs/{id}/resume` (#9, ADR 0013).
- Independent workflow branches run at the same time (up to `AGENTFORGE_MAX_PARALLEL_AGENTS`, default 3). Their approvals are queued and name the asking agent (#10, ADR 0012).
- Budgets also stop a task before a model call whose input alone would pass a token or cost budget (estimated from length, ~0.3 ms per request; no tokenizer needed) (#15).
- Memory graph engine: per-workspace decisions, mistakes and fixes, important files, goals and experience, each with source, confidence, status, links and full history. Agents get relevant items in their brief with the reason, and use `recall` / `remember` tools (listed under Memory tools in the agent editor); low-confidence or conflicting writes wait for the user. After a completed task, one model call suggests up to 5 memories as proposals (`AGENTFORGE_MEMORY_EXTRACT`). Changes to files covered by a recorded decision always ask for approval and show the decision. New Memory page with review, filters, links, history and a recall preview. Ranking has a Python reference and an optional, parity-tested Rust engine (`AGENTFORGE_MEMORY_ENGINE`) (#3).
- Free-tier quotas: a 429 for a used-up quota (daily caps, no credit, long waits) is no longer retried and names the quota and reset time; short rate limits are still retried. Providers can name a fallback that tasks switch to when a quota, credit or budget runs out, shown in the timeline (#16).
- Per-provider budgets and rate limits: tokens and cost per day (UTC) and per task, plus requests per minute. Tasks stop with a clear message before the next model call once a budget is used up; rate limits wait for a free slot. Monitoring shows today's usage against each budget (#15).
- Capability-aware model selection: an agent can pick its model by requirements (tool calling, minimum context, maximum input price, local only). Runs keep the task's model when it qualifies, otherwise use the cheapest provider that does, and explain the choice in the timeline (#13).
- Agent templates, added in one click: Researcher (read-only), Full-stack developer, Test writer, Docs writer and Security reviewer, each with instructions, tools, a turn limit and suggested skills. Suggested skills that are installed are attached; missing ones are listed (#8).
- Initial project documentation baseline.
- Initial architecture direction: React frontend, Python orchestration/API, optional Rust performance core.
- Initial security, contribution, and roadmap policies.

- FastAPI backend with SQLite storage, localhost-only defaults, trusted-host and origin checks.
- Provider adapters for OpenAI-compatible APIs (incl. Ollama, LM Studio) and Anthropic, with retries and connection testing.
- Single-agent runtime with workspace-scoped file tools and shell commands; writes and commands require human approval.
- Runs API with cancellation and Server-Sent Events stream; approvals API.
- React console: provider setup, task composer, live run timeline with approval gates.
- pytest and Vitest test suites.
- `edit_file` tool (exact, unique snippet replacement) and diff previews in approval prompts.
- `search_files` tool with an optional Rust engine (`rust/agentforge-core`, PyO3), parity-tested against the Python engine; see the workspace search benchmark.
- Per-run token usage, shown live in the UI.
- GitHub Actions CI for backend (Linux, Windows), frontend and the Rust crate.

- Team mode: planner, executor and reviewer agents with a live plan checklist and review verdicts.
- Saved workspaces, allowed workspace roots and a folder browser; workspace picker in the composer.
- Docker: Compose stack, hardened images, CI smoke test and image scanning, GHCR release workflow, Docker guide.
- Run again, run search, container-aware model presets.

- Agent profiles, team composition and per-agent providers; agent cards on each task.
- Continue a task and attach earlier tasks as context.
- GitHub integration (repos, issues, pull requests, clone and push with approval).
- Monitoring page with task statistics and live resource usage.

- Workflows: several agent graphs with a job per step, a visual editor, hand-offs and bounded delegation between agents (ADR 0009).
- Skills: ECC catalogue browser, install, custom skills; task skills and agent default skills (ADR 0010).
- Workspaces: overview (size, file types, git), file browser with preview, find files, tasks per workspace, clone from GitHub, choose the default.
- Rust: parallel `workspace_stats` and `find_files`, parity-tested; new `find_files` agent tool.
- UI: light, dark and system themes; app header with status; side-panel editors; styled select, checkbox and switch controls; grouped navigation; redesigned New task page that remembers your last choices.

- Workflow studio on React Flow (`@xyflow/react` 12.12.1, MIT): palette drag and drop, drag-to-connect, undo/redo, duplicate, arrange, mini-map, snap, full screen; live workflow graph on team tasks.
- Task files: uploads (up to 10 files, 25 MB) saved into the workspace and picked workspace files; text is inlined into the brief, bounded.
- Earlier-task context moved to a searchable panel with chips under the task box.
- Chat: conversations with any provider, bounded history, retry on errors, "Make it a task".

- Streaming chat replies (OpenAI-compatible and Anthropic), with Stop.
- Approval and access settings (ask / auto / off per kind of action), as defaults and per task; risky commands always ask; auto-approved actions are marked in the timeline.
- Task pages lay out agents like their workflow (stages, parallel branches); runs store their hand-offs.
- Unfinished New task forms, chat messages, unsaved workflow edits and page tabs survive navigation; lists are cached and refresh in the background.

- MCP servers (stdio): configure, discover tools, and set each tool to off / ask / auto; tools start off, only executors get them, and environment values are write-only and scrubbed from errors (#18).
- Optional LiteLLM adapter for providers without a native adapter (`uv sync --group litellm`).
- Skill marketplace: GitHub, local folder and JSON registry sources next to ECC; search across sources; author, licence and trust warnings in the preview; installs pinned to a commit or version, with update checks (part of #30).
- Approval inbox: every pending approval across tasks with its diff, command or file content, agent and task; keyboard shortcuts; batch approve (with confirmation) and reject of selected requests. The header badge and a sidebar entry open it (#20).
- Provider registry: known providers and models with tool calling, vision, context window and dated list prices; presets come from it, provider rows and the form show what a model can do and warn about missing tool calling or small context; your own values per provider win (#11).
- Skill marketplace, completing #30: pin GitHub skills to a tag or commit, version history with rollback (last 10), sort by update date or popularity and filter by tag (registry metadata), and publish your own skills to a GitHub repository.

### Fixed
- The page no longer scrolls twice (gap under the sidebar).
- Workflow studio controls, mini-map and arrows follow the dark theme.
- Tool calls that models write as text (e.g. qwen2.5-coder on Ollama) are executed; previously the step ended without doing anything.
- Approval prompts no longer take keyboard focus, so a stray keystroke cannot approve an action.
- Local model servers are reached directly even when HTTP(S) proxies are configured.
- Written files keep their line endings on Windows.

### Planned
- Multi-agent workflows (supervisor, planner, reviewer).
- CI pipeline.
- Model routing and fallback.
