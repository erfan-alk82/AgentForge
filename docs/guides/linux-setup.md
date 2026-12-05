# Linux Setup

> Platform-specific commands will be finalized after the first Linux CI and installation tests.

## Requirements

- A supported modern Linux distribution.
- Python 3.12+.
- Node.js LTS and npm.
- Git.
- Ollama for local inference.
- Rust stable + Cargo only when building the optional Rust extension.
- NVIDIA driver and supported CUDA runtime path if using an NVIDIA GPU.

## Recommended practices

- Use a dedicated unprivileged user for AgentForge.
- Use a Python virtual environment.
- Keep secrets in environment variables or a secret manager.
- Bind the API to localhost by default.
- Keep model data, application data, and source code in separate directories.
- Do not run agent-generated code as root.
- Use container or OS-level isolation for untrusted code execution.

## Install

Clone the repository, create a virtual environment, install the Python package, install frontend dependencies, and configure Ollama as described in the general installation guide.

Exact package and service commands will be published after they are validated in CI.
