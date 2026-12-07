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
- [ ] CLI command to check configuration and provider health.
- [x] Unit tests and GitHub Actions CI.
- [ ] Windows setup guide.

## v0.2.0 — Multi-agent workflows

- [x] Supervisor and planner (deterministic supervisor, LLM planner; see ADR 0008).
- [ ] Developer, researcher, and reviewer agent templates (executor and reviewer done; researcher pending).
- [x] Workflow with explicit state and bounded iterations (plain Python instead of LangGraph; ADR 0008).
- [ ] Run history and basic checkpoint persistence (history done; resume after restart pending).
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
- [ ] Parallel branches and resumable team runs.

## v0.3.0 — Model routing

- [ ] Provider abstraction and provider registry.
- [ ] Optional LiteLLM adapter.
- [ ] Capability-aware model selection.
- [ ] Provider health checks, timeouts, retries, and fallback.
- [ ] Per-provider budget and rate-limit configuration.
- [ ] No assumption that free-tier endpoints are unlimited or permanent.

## v0.4.0 — Tools, memory, and security

- [x] Workspace-scoped filesystem tool.
- [x] Human approval service.
- [ ] Audited command execution with explicit policy.
- [ ] SQLite-backed run metadata and memory.
- [ ] MCP integration behind explicit permissions.
- [ ] Tool execution isolation design and threat model.

## v0.5.0 — React dashboard

- [x] React + TypeScript + Vite application.
- [x] Typed API client.
- [x] Task creation and run status.
- [ ] Agent and model configuration views.
- [x] Workflow event timeline.
- [ ] Approval inbox.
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

- [ ] Installation and upgrade path.
- [ ] Supported platform matrix.
- [ ] Stable configuration and API contracts.
- [ ] Security review of tool execution.
- [ ] Documentation and examples.
- [ ] Backup/export and data-retention controls.
- [ ] Release process and compatibility policy.

## Future directions

- Community agent/provider plugins.
- Additional local inference backends.
- More storage backends.
- Multi-user authentication and role-based access.
- Optional remote worker nodes.
- Evaluation harness for routing and agent quality.
