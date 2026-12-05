# Installation Guide

> This guide describes the intended installation. Commands will be finalized as the first runnable release is implemented.

## Requirements

- Windows 11, a supported Linux distribution, or macOS.
- Python 3.12+.
- Node.js LTS and npm for frontend development.
- Git.
- Ollama for local model inference.
- Rust stable + Cargo only if building the optional Rust extension.
- Docker Desktop is optional.

## Clone

```bash
git clone https://github.com/<your-account>/AgentForge.git
cd AgentForge
```

## Python backend

Create a virtual environment and install the project once packaging metadata is available:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

## Frontend

Once the React workspace is initialized:

```bash
cd frontend
npm install
npm run dev
```

## Ollama

Install Ollama from its official website and verify that its local service is running:

```bash
ollama --version
ollama list
```

Pull a small model suitable for your hardware only after checking available RAM and VRAM. Model choice, quantization, and context size affect memory use.

## Configuration

Copy `.env.example` to `.env` and edit local values. Never commit `.env`.

The backend should bind to `127.0.0.1` by default. Do not expose it to a LAN or the public internet without authentication, TLS, and a reviewed security configuration.

## Verify

The first release will provide a CLI health command and an API health endpoint. Until then, this section is a placeholder for the v0.1.0 implementation.

## Troubleshooting

- If Ollama is unavailable, verify that its service is running and that the configured URL is correct.
- If Docker cannot connect, start Docker Desktop and wait for the Linux engine to become ready.
- If a local model fails to load, check free system RAM, VRAM, context length, and other GPU applications.
- On Windows, keep model weights and container data on a drive with sufficient free space. HDD storage works but model loading will be slower than SSD storage.
