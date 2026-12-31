# AgentForge web preview

The web build uses the horizontal Manrope outlines in `frontend/public/brand`.
The editable vector paths and exports live in `AgentForge-logo-patina`.
The desktop shell uses the same palette and wordmark. Generate desktop icons from
`frontend/public/favicon.svg` with `tauri icon` and copy icon.png, icon.ico and icon.icns into `desktop/icons`.

## Run a separate local preview

From the repository root in PowerShell, use an unused loopback port and a
separate Compose project so the preview has its own data and auth volumes.

```powershell
$env:AGENTFORGE_UI_PORT = '8180'
$env:AGENTFORGE_AUTH = 'local'
$env:AGENTFORGE_IMAGE_PREFIX = 'agentforge-web-preview'
$env:AGENTFORGE_RUST_SEARCH = '0'
docker compose -p agentforge-web-preview up -d --build
docker compose -p agentforge-web-preview ps
```

Open [AgentForge](http://127.0.0.1:8180/). Local mode grants access without
a sign-in. Keep the port on loopback. The default workspace is the repository's
`workspace` directory mounted at `/workspaces` in the API container.

## Check the web build

1. Run `npm test` and `npm run build` from `frontend`.
2. Select Light and reload. Check the teal mark and white selected navigation item.
3. Select Dark and reload. Check the sand mark, dark navigation and charcoal cards.
4. Select Match system theme and switch the OS preference. Both the mark and surfaces should update.
5. At a narrow viewport, open navigation and follow the AgentForge logo back to New task.
6. Verify that `/health` and `/api/v1/status` succeed through the web port.

Stop only this preview with `docker compose -p agentforge-web-preview down`.
