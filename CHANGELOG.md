# Changelog

All notable changes to AgentForge will be documented here.

This project follows [Semantic Versioning](https://semver.org/) once public releases begin.

## [Unreleased]

### Added
- Initial project documentation baseline.
- Initial architecture direction: React frontend, Python orchestration/API, optional Rust performance core.
- Initial security, contribution, and roadmap policies.

- FastAPI backend with SQLite storage, localhost-only defaults, trusted-host and origin checks.
- Provider adapters for OpenAI-compatible APIs (incl. Ollama, LM Studio) and Anthropic, with retries and connection testing.
- Single-agent runtime with workspace-scoped file tools and shell commands; writes and commands require human approval.
- Runs API with cancellation and Server-Sent Events stream; approvals API.
- React console: provider setup, task composer, live run timeline with approval gates.
- pytest and Vitest test suites.

### Planned
- Multi-agent workflows (supervisor, planner, reviewer).
- CI pipeline.
- Model routing and fallback.
