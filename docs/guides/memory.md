# Memory

Each workspace has a memory: decisions, mistakes and their fixes, important
files, goals and experience from earlier tasks. Agents read it before they
start, look things up while they work, and record what they learn. You see
and control all of it on the **Memory** page. Items you share reach every
folder of the project, also on other devices.

## What an item is

| Field | Meaning |
|---|---|
| Kind | `decision`, `mistake`, `file`, `goal`, `experience` or `fact` |
| Title, details | One line, plus why / what was rejected / how it was fixed (up to 2,000 characters) |
| Files and folders | Workspace paths it is about (folders end in `/`), up to 10 |
| Source | You, or the agent and task that wrote it, plus an optional reference (file, URL, command) |
| Confidence | 0–1; less certain items rank lower |
| Status | `active`, `proposed` (waits for you), `disputed`, `superseded` (replaced), `deleted` |

Items can be **linked**: depends on, blocks, continues, was decided because
of, contradicts, replaces, relates to. Linked items are recalled together.
Every change is kept in the item's history (who, when, before and after).

## How agents use it

- **Brief.** When a task starts, the workspace memory is searched with the
  task text, file paths written in it and attached files. The best items go
  into every agent's instructions, within a token budget (about 1,200
  tokens), each with its source and the reason it was chosen. The timeline
  shows which items were given and why.
- **Every agent knows about memory.** Its instructions say to look things up
  with `recall` and to record what later tasks should know with `remember`,
  even when the workspace has nothing recorded yet. Both tools are on for
  every agent and listed under **Memory tools** when you edit an agent.
- **`recall` tool.** Agents can look up more while they work (read-only, no
  approval).
- **`remember` tool.** Agents record decisions, mistakes and fixes, important
  files and what worked (up to 20 items per agent per task). An agent's item
  **waits for you** (`proposed`) when its confidence is below 0.5, when it
  contradicts or replaces a recorded item, or when it is a decision about
  files that already have one. Until you confirm it, no agent sees it.
- **Suggestions after a task.** When a task completes and no agent recorded
  anything, one short call to the task's model reads a digest of the run (the
  task, its result, files changed, failures and rejected actions) and suggests
  up to 5 items. They are always saved as **proposed** with the source
  "Memory" and the task, and show in the timeline and under **Waiting for you**.
  Nothing reaches later tasks until you confirm it. Turn this off with
  `AGENTFORGE_MEMORY_EXTRACT=0`; the call counts towards the provider's budget.
- **Repeated check failures.** When the project's test or lint command fails
  the same way a second time, in one task or across the workspace's last 30
  tasks, a `mistake` is **proposed** with the source "Pitfalls". No model is
  called. "The same way" means the same check printed the same error lines
  once paths, line numbers, timings and ids are removed; totals such as
  "3 failed" are ignored. Each pitfall is proposed once, also after you
  discard it (removing it for good with `purge` forgets that). Once you confirm
  it, up to 5 such pitfalls, newest first, go into every later brief for the
  workspace, whatever the task says. What looks like a credential is masked,
  but read the lines before you confirm. See
  [ADR 0036](../decisions/0036-worker-pitfalls.md).
- **Changes to decided files.** When an agent writes or edits a file that an
  active decision covers (the file itself or a folder containing it), the
  change **always asks for approval**, even if your settings let file changes
  run without asking. The approval shows the decisions, and the agent is
  reminded of them in the tool result.

Memory is shown to agents as data, never as instructions: the brief says so,
and an item can't change what agents are allowed to do.

## Sharing with your team

An item belongs to the folder it was written in until **a person shares it with the
project**: **Share with project** on an item, or the checkbox when you add one. Agents
never share, and nothing that existed before is shared by an upgrade.

A shared item:

- appears in every folder that belongs to the same project, including folders with other
  paths on other devices that use the same database ([database guide](database.md)) or the
  same server. A project with several different repositories shares it with all of them.
- is used in briefs and `recall` there, and asks for approval before a covered file
  changes, like the folder's own items. The brief names who wrote it.
- must be confirmed first: proposals cannot be shared.
- can be edited, disputed, deleted or taken back (**Stop sharing**) by any project member;
  the change applies to everyone.

If you confirm an item that replaces a shared one but do not share it, the team keeps the
old decision. Sharing the replacement retires it.

People outside the project cannot read it. Text that looks like a password, token or key is
masked before it is saved. That is a safety net: read what you write and share.

## The Memory page

- **Waiting for you** lists proposals. Confirm makes an item active; if it
  replaces another, the old one becomes `superseded`. Discard deletes it.
- The list shows what agents see (active and disputed items). Filter by kind
  or status, or search titles, details and files.
- Open an item to edit it, confirm, dispute (agents still see it, flagged as
  disputed), make it active again, link it or delete it.
- **What would an agent recall?** runs the same search a task would, so you
  can check what a task will be told and why.

## Ranking

Items are ranked by text relevance (BM25 over title, details and paths),
path matches (same file, a folder containing it, a file in a queried folder,
a file in the same folder), links (relevance spreads up to two links away,
halving each step), confidence and age (half-life of 90 days, never below a
quarter). See [ADR 0011](../decisions/0011-memory-graph.md).

The ranking runs in Python or, when installed, in the optional Rust engine
(`agentforge-core`). Both give the same results; `AGENTFORGE_MEMORY_ENGINE`
chooses (`auto`, `python`, `rust`). See the
[benchmark](../benchmarks/memory-index.md).

## Storage and deletion

Memory is stored in AgentForge's database, SQLite or PostgreSQL (`memory_items`,
`memory_edges`, `memory_history`), per project and workspace folder. Deleting an item
hides it from agents and keeps its history. The API's
`DELETE /api/v1/memory/{id}?purge=true` removes it for good: the item, its
links and its past versions; only a "removed" marker without content stays.

## API

| Method | Path | |
|---|---|---|
| GET | `/api/v1/memory?workspace=…&kind=&status=&q=&min_confidence=` | List items |
| POST | `/api/v1/memory` | Create (active unless `status` is given) |
| GET | `/api/v1/memory/{id}[?workspace=…]` | Item, history and the links seen from that folder |
| PATCH | `/api/v1/memory/{id}` | Edit, change status (`proposed` → `active` confirms) or `shared` |
| DELETE | `/api/v1/memory/{id}[?purge=true]` | Delete, or remove for good |
| GET / POST | `/api/v1/memory/links` | List / create links |
| DELETE | `/api/v1/memory/links/{id}` | Remove a link |
| POST | `/api/v1/memory/recall` | Preview recall for a text and paths |
