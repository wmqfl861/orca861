# Orca861 upstream merge record — 2026-11-29

## Merge identity

- Fork branch: `upgrade/orca-v1.4.281`
- Upstream: `stablyai/orca`
- Upstream release: `v1.4.281`
- Upstream commit: `6d1c1d05c733b7ba27685e586c5b0e9927803654`
- Shared merge base used for the three-way merge: `baf113613eadedae10107b03ee54971b5ea5d4f6`
- Merge commit: `75efa145f7c2e1cd03e94f5e01765feac5b161b1`

## Resolution principles

1. Preserve the upstream application architecture and current runtime contracts wherever possible.
2. Preserve Orca861's Bot Studio, bot profiles, native bot terminal, workflow editor, workflow journal/discussion UI, and Windows packaging resources.
3. Keep service endpoints operator-configured. Do not silently fall back to Orca-hosted production services for cloud auth, connector, push, artifacts, feedback, plugin catalog, changelog, or update nudges.
4. Move fork-owned files and tests to the new upstream module locations instead of retaining stale duplicate paths.
5. Keep the Windows NSIS installer interactive, allow installation-directory selection, and always create a desktop shortcut.

## Important integration points

- Bot Studio IPC is registered in the upstream main-process bootstrap.
- Preload contracts expose both `botStudio.request` and `botTerminal`.
- Bot Studio navigation is available alongside the upstream App Rail.
- `bots` and `bot-workflows` are included in the shared top-level view union, RPC validation, and navigation history.
- The newer upstream connector runtime is retained, but connector startup requires `ORCA_CONNECTOR_URL`.
- Cloud auth requires operator-supplied API URL and client ID; push requires `ORCA_PUSH_GATEWAY_URL`.
- Artifact, feedback, and public-site integrations use operator-owned HTTPS origins.
- Feedback regression tests were moved into `src/main/ipc/feedback/` with the upstream module.

## Verification status

- Git three-way merge tree generated and conflict paths resolved.
- Final merge commit has two parents: the fork branch and upstream v1.4.281.
- Checked key merged files for conflict markers and verified Bot Studio IPC, navigation, view-schema, installer, and endpoint-policy changes are present.
- Confirmed stale pre-move feedback test paths and the old RPC contract path are absent; replacement paths exist.
- Windows compiler diagnostics/file selection passed; Windows typecheck parity passed on the previous validation run; Windows/Linux native smoke passed on the previous validation run.
- Windows installer validation exposed a Windows PowerShell 5.1 `Expand-Archive` overload failure. The CPython ZIP extraction now uses the Windows-provided `tar.exe` reader, and the package/uninstaller version now follows the upstream `package.json` version dynamically.
- A fresh Windows installer build plus install-path, upgrade, relocation, shortcut, and uninstall verification is running. Full unit tests and the final Windows installer artifact are not yet verified. Do not merge into `main` until the relevant checks pass.

## Operator configuration

Set the appropriate HTTPS environment variables for the self-hosted deployment before packaging:

- `ORCA_CLOUD_API_URL`, `ORCA_CLOUD_CLIENT_ID`
- `ORCA_RELAY_URL`, `ORCA_CONNECTOR_URL`, `ORCA_PUSH_GATEWAY_URL`
- `ORCA_ARTIFACTS_API_URL`, `ORCA_FEEDBACK_URL`, `ORCA_PUBLIC_SITE_URL`

Loopback HTTP is limited to unpackaged development builds where the corresponding resolver explicitly allows it.
