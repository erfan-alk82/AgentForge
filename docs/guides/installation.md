# Installing and upgrading AgentForge

Pick one:

| | Best for | You need |
| --- | --- | --- |
| [Docker](#docker) | Using AgentForge with its web UI | Docker |
| [uv tool](#uv-tool-api-only) | Running the backend as a command | [uv](https://docs.astral.sh/uv/) |
| [From source](#from-source) | Development | Python 3.11+, uv, Node.js 22+, Git |

There is no desktop app yet; it is tracked in [#5](https://github.com/erfan-alk82/AgentForge/issues/5).

## Docker

```sh
git clone https://github.com/erfan-alk82/AgentForge.git
cd AgentForge
docker compose up -d --wait
```

Open <http://localhost:8080>. Details: [docker.md](docker.md).

## uv tool (API only)

Installs the `agentforge` command in its own environment. This is the backend and its
HTTP API; the web UI is served by Docker or by the frontend dev server.

```sh
uv tool install "git+https://github.com/erfan-alk82/AgentForge.git#subdirectory=backend"
agentforge --version
agentforge
```

The API listens on <http://127.0.0.1:8000>; check it with `GET /health`. Data is stored
in `./data` unless you set `AGENTFORGE_DATA_DIR`.

## From source

```sh
git clone https://github.com/erfan-alk82/AgentForge.git
cd AgentForge/backend
uv sync
uv run agentforge
```

In a second terminal:

```sh
cd AgentForge/frontend
npm ci
npm run dev
```

Open <http://localhost:5173>.

### Optional: the Rust accelerators

AgentForge works without them. Each release attaches prebuilt `agentforge-core` wheels
for Windows, macOS and Linux (one wheel per platform for Python 3.11 and newer), so no
Rust toolchain is needed:

```sh
uv pip install ./agentforge_core-<version>-cp311-abi3-<platform>.whl
```

If no wheel matches your platform, keep the pure-Python default or build it with
`uv sync --group rust` (needs Rust).

## Upgrading

1. Read the [changelog](../../CHANGELOG.md), especially anything under **Breaking**.
2. Make a backup: `agentforge backup` (from source: `uv run agentforge backup`).
3. Stop AgentForge and update it:
   - Docker: `git pull`, then `docker compose up -d --build --wait`
   - uv tool: `uv tool upgrade agentforge`
   - Source: `git pull`, then `uv sync` in `backend/` and `npm ci` in `frontend/`
4. Start it again.

On the first start after an upgrade that changes the database, AgentForge copies the old
database to `backups/before-upgrade-*.db` in the data folder before touching it. The
newest five of these are kept.

Backups contain your provider API keys, like the database itself. Keep them private.

## Rolling back

1. Stop AgentForge.
2. Install the previous version (check out the previous tag, or use the previous image).
3. Restore the database from before the upgrade:

   ```sh
   agentforge restore data/backups/before-upgrade-v0-20261216-101500-000000.db
   ```

   The database being replaced is saved first (`before-restore-*.db`), so this can be
   undone. In Docker, run it in the backend container against `/data`.
4. Start AgentForge.

Work done after the upgrade is not in the restored database. A version of AgentForge
that has schema versioning refuses to open a database written by a newer one and tells
you so, instead of risking your data.

## Troubleshooting

- **Ollama is unreachable from Docker:** use `http://host.docker.internal:11434/v1`.
- **"was written by a newer AgentForge":** upgrade AgentForge, or restore a backup as above.
- **A local model fails to load:** check free RAM, VRAM and the context size.
