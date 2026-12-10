# AgentForge Roadmap

This roadmap describes direction, not a guarantee of delivery dates. Items are planned until implemented and tested.

## Guiding priorities

1. Deliver a reliable single-user local experience.
2. Establish clean interfaces between orchestration, providers, tools, and UI.
3. Add multi-agent workflows with observable state.
4. Add safe tool execution and approval gates.
5. Optimize measured bottlenecks rather than prematurely distributing services.

## v0.1.0 — Foundation

- [x] Python package skeleton and configuration loading.
- [x] FastAPI health endpoint.
- [x] Ollama provider adapter.
- [x] One basic agent with a typed request/response contract.
- [ ] CLI command to check configuration and provider health. [#6](https://github.com/erfan-alk82/AgentForge/issues/6)
- [x] Unit tests and GitHub Actions CI.
- [ ] Windows setup guide. [#7](https://github.com/erfan-alk82/AgentForge/issues/7)

## v0.2.0 — Multi-agent workflows

- [x] Supervisor and planner (deterministic supervisor, LLM planner; see ADR 0008).
- [ ] Developer, researcher, and reviewer agent templates (executor and reviewer done; researcher pending). [#8](https://github.com/erfan-alk82/AgentForge/issues/8)
- [x] Workflow with explicit state and bounded iterations (plain Python instead of LangGraph; ADR 0008).
- [ ] Run history and basic checkpoint persistence (history done; resume after restart pending). [#9](https://github.com/erfan-alk82/AgentForge/issues/9)
- [x] Workflow trace and error reporting (agent-tagged events, plan and review in the UI).
- [x] Saved workspaces with allowed roots and a folder browser.
- [x] Agent profiles, team composition and per-agent model selection.
- [x] Continue tasks and carry context between tasks.
- [x] GitHub integration with approval-gated write actions.
- [x] Monitoring of tasks, tokens and machine resources.
- [x] Workflow graphs with jobs, hand-offs and bounded delegation (ADR 0009).
- [x] Skills from the ECC catalogue and custom skills (ADR 0010).
- [x] Workspace overview, file browser, clone from GitHub.
- [x] Workflow studio with drag and drop, undo/redo and a live run graph.
- [x] Files with tasks (uploads and workspace files).
- [x] Built-in chat with any provider.
- [x] Streaming replies in chat.
- [x] Approval and access settings, globally and per task.
- [ ] Parallel branches and resumable team runs. [#10](https://github.com/erfan-alk82/AgentForge/issues/10) [#9](https://github.com/erfan-alk82/AgentForge/issues/9)

## v0.3.0 — Model routing

- [x] Provider abstraction and provider registry. [#11](https://github.com/erfan-alk82/AgentForge/issues/11)
- [ ] Optional LiteLLM adapter. [#12](https://github.com/erfan-alk82/AgentForge/issues/12)
- [ ] Capability-aware model selection. [#13](https://github.com/erfan-alk82/AgentForge/issues/13)
- [ ] Provider health checks, timeouts, retries, and fallback. [#14](https://github.com/erfan-alk82/AgentForge/issues/14)
- [ ] Per-provider budget and rate-limit configuration. [#15](https://github.com/erfan-alk82/AgentForge/issues/15)
- [ ] No assumption that free-tier endpoints are unlimited or permanent. [#16](https://github.com/erfan-alk82/AgentForge/issues/16)

## v0.4.0 — Tools, memory, and security

- [x] Workspace-scoped filesystem tool.
- [x] Human approval service.
- [ ] Audited command execution with explicit policy. [#17](https://github.com/erfan-alk82/AgentForge/issues/17)
- [ ] SQLite-backed run metadata and memory (now the memory graph engine). [#3](https://github.com/erfan-alk82/AgentForge/issues/3)
- [x] MCP integration behind explicit permissions (stdio servers). [#18](https://github.com/erfan-alk82/AgentForge/issues/18)
- [ ] Tool execution isolation design and threat model. [#19](https://github.com/erfan-alk82/AgentForge/issues/19)

## v0.5.0 — React dashboard

- [x] React + TypeScript + Vite application.
- [x] Typed API client.
- [x] Task creation and run status.
- [ ] Agent and model configuration views (agents done; model parameters pending). [#21](https://github.com/erfan-alk82/AgentForge/issues/21)
- [x] Workflow event timeline.
- [ ] Approval inbox. [#20](https://github.com/erfan-alk82/AgentForge/issues/20)
- [x] Accessible responsive layout.

## v0.6.0 — Rust performance core

- [x] Benchmark Python hot paths first.
- [x] Identify a bounded CPU-heavy component worth optimizing.
- [x] Implement a Rust crate with a small API.
- [x] Expose it through PyO3/maturin if in-process integration is appropriate.
- [x] Keep a pure-Python fallback.
- [x] Publish benchmark methodology and results ([workspace search](docs/benchmarks/workspace-search.md)).

Rust is not a requirement for using AgentForge. It must not make installation harder for users who do not need the optimized component.

## v1.0.0 — Stable public release

- [ ] Installation and upgrade path. [#22](https://github.com/erfan-alk82/AgentForge/issues/22)
- [ ] Supported platform matrix. [#23](https://github.com/erfan-alk82/AgentForge/issues/23)
- [ ] Stable configuration and API contracts. [#24](https://github.com/erfan-alk82/AgentForge/issues/24)
- [ ] Security review of tool execution. [#25](https://github.com/erfan-alk82/AgentForge/issues/25)
- [ ] Documentation and examples. [#26](https://github.com/erfan-alk82/AgentForge/issues/26)
- [ ] Backup/export and data-retention controls. [#27](https://github.com/erfan-alk82/AgentForge/issues/27)
- [ ] Release process and compatibility policy. [#28](https://github.com/erfan-alk82/AgentForge/issues/28)

## Planned epics

- [ ] Memory graph engine: shared, sourced knowledge for agents. [#3](https://github.com/erfan-alk82/AgentForge/issues/3)
- [ ] Skills marketplace with many sources, not only ECC. [#30](https://github.com/erfan-alk82/AgentForge/issues/30)
- [ ] Full CLI for AgentForge. [#4](https://github.com/erfan-alk82/AgentForge/issues/4)
- [ ] Desktop app for AgentForge. [#5](https://github.com/erfan-alk82/AgentForge/issues/5)

Each issue includes a "Rust consideration": whether that part is worth doing in the optional Rust core for speed.

## Backlog

- Shareable agent packages and a community hub. [#29](https://github.com/erfan-alk82/AgentForge/issues/29)

## Future directions

- Community agent/provider plugins.
- Additional local inference backends.
- More storage backends.
- Multi-user authentication and role-based access.
- Optional remote worker nodes.
- Evaluation harness for routing and agent quality.
