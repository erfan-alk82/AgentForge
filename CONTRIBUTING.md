# Contributing to AgentForge

Thanks for considering a contribution. AgentForge is intended to be modular, testable, secure by default, and welcoming to contributors.

## Before you start

1. Read [README.md](README.md) and the architecture documents.
2. Search existing GitHub Issues and Discussions before opening a new issue.
3. For significant changes, open an issue or discussion first so the design can be agreed upon.
4. Never include API keys, private prompts, user data, model files, or local database files in a contribution.

## Development areas

- `frontend/`: React + TypeScript + Vite.
- `src/agentforge/`: Python API, orchestration, provider adapters, and application services.
- `rust/`: Rust library for measured performance-sensitive functionality.
- `docs/`: architecture decisions, guides, and user documentation.
- `tests/`: automated tests.

## Development setup

The exact commands may change during the bootstrap milestone. The intended toolchains are:

- Python 3.12+
- Node.js LTS
- Rust stable + Cargo (only when working on Rust components)
- Ollama for local-model integration tests

Use isolated Python environments. Do not install project dependencies globally.

## Contribution workflow

1. Fork the repository.
2. Create a focused branch, for example `feat/provider-health-check`.
3. Make the smallest coherent change.
4. Add or update tests.
5. Update documentation when behavior, configuration, or public interfaces change.
6. Run relevant formatters, linters, and tests.
7. Open a pull request using the repository template.

## Code expectations

### Python

- Add type hints to public functions.
- Keep orchestration and I/O boundaries explicit.
- Prefer async I/O for network and provider calls.
- Avoid blocking the event loop.
- Validate external input with Pydantic or equivalent schemas.
- Do not silently swallow exceptions.

### Rust

- Keep the public Rust API small and documented.
- Avoid unsafe Rust unless essential; document and review every unsafe block.
- Return structured errors rather than panicking on user input.
- Add benchmarks before claiming a performance improvement.
- Keep Python bindings thin and stable.

### React and TypeScript

- Use TypeScript in strict mode.
- Keep API access in a typed client layer rather than scattering fetch calls through components.
- Provide loading, empty, and error states.
- Ensure keyboard accessibility and responsive layouts.
- Do not place secrets in frontend environment variables. Anything shipped to a browser is public.

## Tests

Contributions should include tests appropriate to the change:

- Unit tests for deterministic logic.
- Integration tests for provider adapters and persistence.
- End-to-end tests for complete user workflows.

Tests must not require paid API access by default. Use mocked providers or local test fixtures. Tests that require Ollama or external services must be clearly marked.

## Pull requests

A pull request should explain:

- What changed and why.
- How it was tested.
- Any configuration or migration impact.
- Security implications.
- Screenshots for visible UI changes, where useful.

Keep pull requests focused. Avoid combining unrelated refactors and features.

## License

By submitting a contribution, you agree that it will be distributed under the project's Apache-2.0 license, subject to the repository's contribution terms.
