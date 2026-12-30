# Signed updates

Development builds omit AGENTFORGE_UPDATE_PUBKEY and make no update requests.
For release builds, set this environment variable to the base64 Tauri public
key at compile time. Keep TAURI_SIGNING_PRIVATE_KEY and its password only in
the protected signing environment. Enable bundle.createUpdaterArtifacts in
the release build override. Platform signing and notarization are separate.

Upload the signed installers, macOS update archive, matching signatures and
latest.json to the same GitHub release. The manifest needs a version higher
than the installed version and a platforms map keyed by target and architecture
(e.g. windows-x86_64). Each entry contains an HTTPS asset URL and the contents
of its .sig file. Preserve filenames and the vX.Y.Z tag. Do not mark the release
latest until every target and signature has been checked.

Test a signed upgrade in a disposable profile. Cancel the first prompt and
confirm the version did not change. Repeat with a mismatched signature and
confirm installation fails. Finally install the valid build and confirm that
the existing database, workspace list and pending approvals survive.
