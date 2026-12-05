# Documentation bundle contents

This archive contains the Markdown documentation baseline for AgentForge:
- Root project governance and overview documents
- Architecture documentation and Architecture Decision Records (ADRs)
- User and contributor guides
- GitHub issue and pull request templates

Architecture decisions included:
- React + TypeScript + Vite frontend
- Python + FastAPI + LangGraph application backend
- Optional Rust library integrated through PyO3/maturin after profiling
- Ollama first, provider-neutral model interface, optional LiteLLM
- SQLite for initial local persistence
- Modular monolith first; no premature microservices

Important: These documents describe a proposed initial design. They do not mean the corresponding application code is already implemented.

Suggested repository additions when you scaffold the code:
- `frontend/` for the React application
- `rust/` for the optional Rust crate
- `src/agentforge/` for the Python package
