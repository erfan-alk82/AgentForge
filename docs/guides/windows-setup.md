# Windows setup (10 and 11)

Run commands in PowerShell as your normal user. Only the two steps marked **administrator**
need more.

Pick one way:

| | Choose it when | You need |
| --- | --- | --- |
| [Docker Desktop](#docker-desktop) | You want to use AgentForge; agent commands stay in a Linux container | Git, Docker Desktop |
| [Native](#native-uv-and-node) | You develop AgentForge, or agents must use your Windows tools | Git, [uv](https://docs.astral.sh/uv/getting-started/installation/), [Node.js](https://nodejs.org/) 22 or newer |

In both cases, clone into a short path such as `D:\AI\AgentForge` (see [Long paths](#long-paths)).

## Docker Desktop

1. Install [Git](https://git-scm.com/download/win) and
   [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/), then start
   Docker Desktop and wait for the engine to be running.
2. Check it. `docker --version` alone does not prove the engine runs.

   ```powershell
   docker version
   ```

3. Start AgentForge:

   ```powershell
   git clone https://github.com/erfan-alk82/AgentForge.git
   ```

   ```powershell
   cd AgentForge
   ```

   ```powershell
   docker compose up -d --build --wait
   ```

4. Open <http://localhost:8080>.

Agents see only the `.\workspace` folder, and their commands run in Linux, not PowerShell. To
use another folder or port, and for everything else, see the [Docker guide](docker.md).

## Native (uv and Node)

1. Start the API. `uv` downloads a suitable Python (3.11 or newer) if you have none.

   ```powershell
   git clone https://github.com/erfan-alk82/AgentForge.git
   ```

   ```powershell
   cd AgentForge\backend
   ```

   ```powershell
   uv sync
   ```

   ```powershell
   uv run agentforge
   ```

   It listens on `127.0.0.1:8000` and keeps its data in `backend\data`.

2. In a second terminal, start the UI:

   ```powershell
   cd AgentForge\frontend
   ```

   ```powershell
   npm ci
   ```

   ```powershell
   npm run dev
   ```

3. Open <http://localhost:5173>, choose **AI providers**, add a provider, press **Test**, then
   start a task. To check the database, run `uv run agentforge doctor` in `backend`.

Settings are environment variables ([list](configuration.md)). A native run does not read
`.env`; set them in the terminal before starting, for that terminal only:

```powershell
$env:AGENTFORGE_DATA_DIR = "D:\AI\Data"
```

Existing data is not moved for you: to keep it, stop AgentForge and move the folder's content
first. With the data folder moved, the UI server must be told where the access token is.
Set this in the second terminal before `npm run dev`:

```powershell
$env:AGENTFORGE_TOKEN_FILE = "D:\AI\Data\auth-token"
```

## PowerShell as the command shell

In a native run, agent commands and checks run as
`powershell.exe -NoProfile -NonInteractive -Command ...` in the workspace folder. This is
Windows PowerShell 5.1, even if you have PowerShell 7:

- `&&` and `||` do not work; separate commands with `;`.
- Your profile is not loaded, so aliases and functions defined there are missing.
- Nothing can prompt for input.
- Restart AgentForge after installing a tool, so that commands find it on `PATH`.
- A command is stopped after 120 seconds (`AGENTFORGE_COMMAND_TIMEOUT_S`).

This is not a sandbox: an approved command runs as your user
([approvals](approvals.md)).

### "Running scripts is disabled on this system"

Windows can block `npm`, `npx` and other `.ps1` shims. Either call `npm.cmd` instead, or allow
local scripts for your user only:

```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```

`RemoteSigned` still blocks unsigned downloaded scripts, but it applies to everything you run,
not only AgentForge. For one terminal only (and the AgentForge started from it), use
`-Scope Process` instead. Do not change the machine-wide policy. A policy set by your
organisation wins over both.

## Long paths

`node_modules` and deep projects can pass Windows' 260 character limit. Try these in order:

1. Keep the clone and your workspaces in short paths.
2. Let Git handle long paths:

   ```powershell
   git config --global core.longpaths true
   ```

3. **Administrator**, affects the whole computer: turn on
   [Windows long path support](https://learn.microsoft.com/windows/win32/fileio/maximum-file-path-limitation),
   then restart. Some programs still keep the old limit.

   ```powershell
   New-ItemProperty -Path "HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem" -Name LongPathsEnabled -Value 1 -PropertyType DWORD -Force
   ```

## Antivirus exclusion (optional)

Skip this unless real-time scanning visibly slows AgentForge or locks its database. An excluded
folder is not scanned, so anything harmful put there goes unnoticed.

Exclude the data folder only, never the repository or your whole drive. By default agents'
workspace is inside it (`data\workspace`), so first move that out, or agents' files would not be
scanned either. Set this before starting the API:

```powershell
$env:AGENTFORGE_DEFAULT_WORKSPACE = "D:\AI\Projects"
```

Also check that no saved workspace (**Workspaces** page) is inside the data folder. Then,
**administrator**, with your own data folder's full path:

```powershell
Add-MpPreference -ExclusionPath "D:\AI\Data"
```

Undo it with `Remove-MpPreference -ExclusionPath "D:\AI\Data"`. These commands are for Microsoft
Defender; other antivirus products have their own settings. This applies to native runs only:
Docker keeps its data in a volume.

## Local models

Agents need a model that supports tool calling.

**Ollama:** install [Ollama](https://ollama.com/download/windows), then fetch a model:

```powershell
ollama pull qwen2.5-coder:7b
```

In **AI providers**, pick **Ollama (local)**.

**LM Studio:** install [LM Studio](https://lmstudio.ai/), download a model with tool support,
and start its local server. Pick **LM Studio (local)** and set the model to the name LM Studio
shows.

| | Base URL, native | Base URL, AgentForge in Docker |
| --- | --- | --- |
| Ollama | `http://localhost:11434/v1` | `http://host.docker.internal:11434/v1` |
| LM Studio | `http://localhost:1234/v1` | `http://host.docker.internal:1234/v1` |

See [providers](providers.md) for budgets, fallbacks and model requirements.

### Model folder and GPU

To store Ollama models on another drive, set `OLLAMA_MODELS` for your user, then restart Ollama.
Do not move an existing model folder while Ollama runs.

```powershell
[Environment]::SetEnvironmentVariable("OLLAMA_MODELS", "D:\AI\Models", "User")
```

```powershell
ollama list
```

To see how much memory the computer has:

```powershell
Get-CimInstance Win32_ComputerSystem | Select-Object @{N="RAM_GB";E={[math]::Round($_.TotalPhysicalMemory/1GB,2)}}
```

With an NVIDIA card, `nvidia-smi` shows its memory and, during a reply, whether it is used.
With 6 GB, start with a small quantized model and a modest context length. Models and Docker's
disk image are large: check free space first, and move Docker's image only through Docker
Desktop's settings.

## Rust engine (optional)

Everything works without it. It speeds up search, folder scans and memory ranking
([details](rust-acceleration.md)). The Docker image already includes it
(`AGENTFORGE_RUST_SEARCH=1`).

For a native run, either:

- **Prebuilt wheel**, no compiler needed. Releases are meant to carry one for Windows, but none
  has been published yet. Once there is one, download the `win_amd64.whl` file and, in
  `backend`:

  ```powershell
  uv pip install .\agentforge_core-<version>-cp311-abi3-win_amd64.whl
  ```

- **Build it:** install [rustup](https://rustup.rs) and the
  [Visual Studio Build Tools](https://visualstudio.microsoft.com/visual-cpp-build-tools/) with
  **Desktop development with C++**, open a new terminal, and in `backend`:

  ```powershell
  uv sync --group rust
  ```

A later plain `uv sync` removes it again, so repeat the step after upgrading.

**Confirm it is in use.** Before starting the API, require it:

```powershell
$env:AGENTFORGE_SEARCH_ENGINE = "rust"
```

```powershell
$env:AGENTFORGE_MEMORY_ENGINE = "rust"
```

Then `uv run agentforge` fails to start if the extension cannot be loaded. In the UI, a
workspace's page says which engine scanned it ("Scanned with the Rust engine").

## Troubleshooting

| What you see | What to do |
| --- | --- |
| `uv`, `node` or `git` "is not recognized" | Install it, then open a new terminal. |
| "Running scripts is disabled on this system" | [Execution policy](#running-scripts-is-disabled-on-this-system). |
| `failed to connect` or `dockerDesktopLinuxEngine` from Docker | Start Docker Desktop and wait. Check `wsl --status`. |
| Port 8000 is already in use | Before starting: `$env:AGENTFORGE_PORT = "8001"`, and in the UI terminal `$env:AGENTFORGE_API_URL = "http://127.0.0.1:8001"`. |
| Port 8080 is already in use (Docker) | Set `AGENTFORGE_UI_PORT` in `.env`. |
| "Could not reach the provider (...). Check the base URL." | Start Ollama or LM Studio's server and check the base URL in the table above. |
| "The provider timed out." | A large local model can be slow to load. Try a smaller one, or raise `AGENTFORGE_PROVIDER_TIMEOUT_S`. |
| "Command timed out" in a task | Raise `AGENTFORGE_COMMAND_TIMEOUT_S`, or ask for a shorter command. |
| "This request needs the local API token." | The UI server cannot read the token; set `AGENTFORGE_TOKEN_FILE` as above. |
| "Filename too long" from Git or npm | [Long paths](#long-paths). |
