# AgentForge Desktop

Build the existing React application with Node 24 and run the Rust shell
from the repository root. See ADR 0058 for OS prerequisites.

```sh
npm ci --prefix frontend
npm run build --prefix frontend
python desktop/prepare.py
cargo run --manifest-path desktop/Cargo.toml --features custom-protocol
```

A second launch focuses the first window. The React app keeps its normal
web deployment. The desktop window has no shell or file system capabilities.

## Packaging and acceptance

After the steps above, run these commands from desktop/ on the target OS.
On Windows substitute payload/runtime/python.exe for payload/runtime/bin/python3.

```sh
payload/runtime/bin/python3 -I -B tests/runtime.py
cargo check --locked --features custom-protocol
npx --yes --package @tauri-apps/cli@2.13.1 tauri build
```

Find installers under target/release/bundle. The Desktop installers workflow
builds unsigned test artifacts and runs the installed executable with
--desktop-smoke. This starts a separate temporary database, requests the
React app and authenticated API in the native WebView, then exits. The second
pass checks persistence after upgrading from a synthetic 1.1.99 build of
the same source. The executable verifies its version on both passes.
Only the current installer is uploaded. This checks installer replacement
and data retention. It does not simulate a historical database migration.
Before publishing, also test an upgrade from the previous signed version
using releases.md and try the folder picker, login preference, tray, approval
notification and an actual streamed run on every supported platform.

## Using the application

Closing the window keeps the local server running. Select Open AgentForge
or Quit AgentForge in the tray. Start at login is opt-in. Workspaces offers
Browse on computer and applies the same server-side roots as the web UI.
Use Export database in the tray or Save full database backup under project
data settings. Pick a new filename and store the copy privately.

The database lives in the OS application data directory under
com.agentforge.desktop/data. Backups exclude workspace files and secret keys.
Preserve both separately. To recover, quit fully, keep the old data directory
as a fallback, and restore the copy as agentforge.db in a fresh data directory
with the original encryption key available (ADR 0018). External provider
CLIs and Git still require their own installation.
