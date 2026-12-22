# syntax=docker/dockerfile:1.7
# AgentForge API. Build context: repository root.
#
#   docker build -f backend/Dockerfile -t agentforge-backend .
#   docker build -f backend/Dockerfile --build-arg RUST_SEARCH=0 .   # skip the Rust engine
#
# Targets: `runtime` (default, production-like) and `dev` (hot reload + test tools).

ARG PYTHON_IMAGE=python:3.12-slim-trixie
ARG RUST_IMAGE=rust:1-bookworm
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.12.10
# 1 = build the optional Rust search engine into the image, 0 = pure Python.
ARG RUST_SEARCH=1
# 1 = include the optional PostgreSQL driver (psycopg). Not in uv.lock: installed on demand.
ARG WITH_POSTGRES=0

FROM ${UV_IMAGE} AS uv

# ---------------------------------------------------------------------------
# Optional Rust wheel (agentforge-core). Unused stages are skipped by BuildKit.
FROM ${RUST_IMAGE} AS rust-wheel-1
COPY --from=uv /uv /uvx /bin/
WORKDIR /src
COPY rust/agentforge-core/ rust/agentforge-core/
RUN --mount=type=cache,target=/usr/local/cargo/registry \
    --mount=type=cache,target=/root/.cache/uv \
    uv python install 3.12 \
    && uvx maturin build --release --strip \
        --manifest-path rust/agentforge-core/Cargo.toml \
        --interpreter "$(uv python find 3.12)" \
        --out /wheels

FROM busybox:1.38 AS rust-wheel-0
RUN mkdir /wheels

FROM rust-wheel-${RUST_SEARCH} AS rust-wheel

# ---------------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS base
COPY --from=uv /uv /bin/
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:${PATH}"
# Apply OS security updates at build time (the base image can lag behind).
# git and ca-certificates are useful to the agent's shell; nothing else is added.
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
# uv validates the lockfile against the optional Rust path dependency's metadata
# (backend/pyproject.toml points at ../rust/agentforge-core, i.e. /rust/...).
COPY rust/agentforge-core/pyproject.toml rust/agentforge-core/Cargo.toml /rust/agentforge-core/
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project

# ---------------------------------------------------------------------------
FROM base AS runtime
COPY backend/agentforge ./agentforge
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,from=rust-wheel,source=/wheels,target=/wheels \
    uv sync --locked --no-dev \
    && if ls /wheels/*.whl >/dev/null 2>&1; then uv pip install --no-deps /wheels/*.whl; fi
ARG WITH_POSTGRES
RUN --mount=type=cache,target=/root/.cache/uv \
    if [ "${WITH_POSTGRES}" = "1" ]; then uv pip install "psycopg[binary,pool]>=3.2,<4"; fi

ARG APP_UID=10001
ARG APP_GID=10001
RUN groupadd --gid "${APP_GID}" agentforge \
    && useradd --uid "${APP_UID}" --gid "${APP_GID}" --create-home --shell /bin/sh agentforge \
    && mkdir -p /data /workspaces /auth \
    && chown agentforge:agentforge /data /workspaces /auth
USER agentforge

ENV AGENTFORGE_HOST=0.0.0.0 \
    AGENTFORGE_PORT=8000 \
    AGENTFORGE_DATA_DIR=/data \
    AGENTFORGE_DEFAULT_WORKSPACE=/workspaces \
    AGENTFORGE_WORKSPACE_ROOTS=/workspaces \
    AGENTFORGE_IN_CONTAINER=1
EXPOSE 8000
VOLUME ["/data"]
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status != 200)"]
CMD ["python", "-m", "agentforge"]

# ---------------------------------------------------------------------------
FROM runtime AS dev
USER root
# --inexact keeps the Rust wheel installed above.
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --inexact
USER agentforge
CMD ["uvicorn", "agentforge.app:create_app", "--factory", "--reload", "--host", "0.0.0.0", "--port", "8000"]
