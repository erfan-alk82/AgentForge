# Supported platforms

- **Supported:** tested in CI on every pull request. A failure is a bug we fix.
- **Best effort:** expected to work, not tested. Reports and patches are welcome.
- **Unsupported:** known not to work, or past its end of life.

## Operating systems and processors

| Platform | Backend | Rust engine wheel | Rust parity tests | Docker images |
| --- | --- | --- | --- | --- |
| Linux x86_64 (Ubuntu) | Supported | Built | Run | Supported |
| Linux arm64 | Supported | Build from source | Run | Best effort |
| Windows x86_64 | Supported | Built | Run | Docker Desktop: best effort |
| macOS arm64 | Supported | Built | Run | Docker Desktop: best effort |
| macOS x86_64 | Best effort | Built | Not run | Best effort |
| Windows arm64, 32-bit systems | Best effort | Build from source | Not run | Best effort |

Other Linux distributions with glibc are best effort. Benchmark numbers are in
[docs/benchmarks](../benchmarks/) and were not measured on every platform.

## Versions

| Component | Supported | Best effort | Unsupported |
| --- | --- | --- | --- |
| Python | 3.11, 3.12, 3.13 | 3.14 | 3.10 and older |
| Node.js (web app) | 22, 24 | 26 | 20 and older |
| SQLite | the one bundled with Python | | |
| PostgreSQL | 14, 17 | 15, 16, 18 | 13 and older |
| Browsers | current Chrome, Edge, Firefox | current Safari | Internet Explorer |

Browsers are not tested in CI; "supported" there means we fix what you report.

## Model servers

CI never calls a real model. The adapters are tested against scripted replies, so what is
supported is the protocol, and a particular server is best effort.

| Server or service | Adapter | Level |
| --- | --- | --- |
| OpenAI-compatible HTTP API | `openai_compatible` | Supported protocol |
| Anthropic Messages API | `anthropic` | Supported protocol |
| Ollama, LM Studio, llama.cpp server, vLLM | `openai_compatible` | Best effort |
| Services reached through LiteLLM | `litellm` (optional) | Best effort |

Tool use depends on the model; small local models may call tools unreliably.

## Keeping this true

`.github/workflows/ci.yml` is the source, with `macos.yml` for macOS. A test checks that every Python and Node version it
runs is listed here as supported.
