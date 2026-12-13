# ADR 0011: Memory graph engine

- **Status:** Accepted
- **Date:** 2026-12-10
- **Builds on:** [ADR 0003](0003-rust-python-boundary.md), [ADR 0005](0005-local-first-storage.md), [ADR 0007](0007-rust-workspace-search.md)
- **Issue:** [#3](https://github.com/erfan-alk82/AgentForge/issues/3)

## Context

Agents start every task from zero. They repeat mistakes, re-read the same
files and can undo decisions the user made earlier. The memory has to be
shared between agents and tasks, show where every item came from, stay under
the user's control, and never become a way to give agents instructions.

## Decision

- **Model.** Memory items per workspace folder: kind (decision, mistake, file,
  goal, experience, fact), title, details, paths, source (user or agent and
  task, plus a reference), confidence and status (active, proposed, disputed,
  superseded, deleted). Typed links between items (depends on, blocks,
  continues, decided by, contradicts, supersedes, relates to). Every change is
  kept in a history table. Stored in the existing SQLite database
  (`memory_items`, `memory_edges`, `memory_history`); no new service.
- **Ranking.** A lazy in-memory index per workspace: BM25 over title (twice),
  details and path names; path matches (exact 1.0, folder containing the file
  0.8, file in a queried folder 0.6, same folder 0.3); links spread relevance
  up to two hops, halving each hop; the score is multiplied by confidence and
  recency (90-day half-life, floor 0.25). Tokenizing happens only in Python so
  both engines get identical input.
- **Engines.** `PythonMemoryIndex` is the reference. `agentforge_core.MemoryIndex`
  (Rust, PyO3, optional) is a port with identical arithmetic order and
  tie-breaks; parity tests compare both on random corpora.
  `AGENTFORGE_MEMORY_ENGINE=auto|python|rust`, default `auto` (Rust when
  installed). Ranking is CPU-bound and grows with the corpus (see the
  [benchmark](../benchmarks/memory-index.md)), which is the case ADR 0003
  allows Rust for.
- **Agents.** Each task's brief gets the best items within a token budget,
  each with its source and the reason it was chosen; text is flattened to one
  line per field and introduced as data, not instructions. Agents get
  `recall` (read-only) and `remember` (up to 20 writes per agent and task).
- **User control.** Agent writes wait for the user (`proposed`) when they are
  unsure (confidence < 0.5), contradict or replace a recorded item, or are a
  decision about files that already have one. Superseding takes effect only
  when the user confirms.
- **Guard.** `write_file` / `edit_file` on a file that an active decision
  covers always asks for approval, even with file changes set to run without
  asking, and the approval shows the decisions. Paths are resolved like the
  file tools resolve them; when memory can't be checked, the change asks.

## Consequences

- Memory only adds approvals; it can never remove one or widen what agents
  may do.
- Agents rarely call `remember` on their own, so every agent's instructions
  mention memory, and after a completed run in which no agent recorded
  anything, one call to the run's model suggests up to 5 items from a digest
  of the run. Suggestions are always proposed; the user confirms them. The
  call uses the run's provider, budgets and fallbacks, and can be turned off
  (`AGENTFORGE_MEMORY_EXTRACT=0`).
- Changing the ranking means changing both engines; the parity tests fail
  otherwise.
- No embeddings yet: recall is lexical plus paths and links. A vector score
  can be added as another term later without changing the storage.
