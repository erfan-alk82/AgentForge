# ADR 0058 • AgentForge Desktop

Proposed for #231, part of #5.

Use Tauri 2 and the existing React build. Windows x64 is the first acceptance
target. Electron provides a consistent Chromium engine and a working prototype
on feature/5-desktop. Tauri avoids shipping Chromium and uses WebView2, WKWebView
and WebKitGTK. Measure installed size, idle memory, startup, SSE and workflow
editor behavior on each target before release. No CPU workload moves to Rust.

Ship relocatable CPython with the locked backend. Freezing only the server would
break projectmem and evaluations that launch sys.executable. Rust owns one
child per profile. Its stdin is the lifetime signal. Serve the production UI
and API from one ephemeral IPv4 loopback origin for native EventSource,
downloads and relative URLs. Exchange a single-use launch nonce for a private
browser session. Never send the backend token to React. Deny navigation away
from this origin and expose no general shell or filesystem IPC. The server
continues to enforce project roles, workspace roots and approvals.

Build NSIS, DMG and AppImage in CI. Use the Tauri updater with an embedded
public key and separately managed signing secret. Development builds are
offline for updates. Release gates include native platform signing, notarization
where applicable, install and upgrade with existing data, and recovery tests.

Windows builders need MSVC C++ Build Tools, a Windows SDK, WebView2, Rust stable,
Node 24, Python 3.12 and uv. End users need the installer and WebView2.
Keep the Electron branch until platform acceptance is complete.
