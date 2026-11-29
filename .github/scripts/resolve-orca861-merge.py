from pathlib import Path
import os
import re
import subprocess

CUSTOM = os.environ["CUSTOM"]
TARGET = os.environ["TARGET"]
ROOT = Path.cwd()


def exists_in(ref: str, path: str) -> bool:
    return subprocess.run(
        ["git", "cat-file", "-e", f"{ref}:{path}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ).returncode == 0


def show(ref: str, *candidates: str) -> str:
    for path in candidates:
        if exists_in(ref, path):
            return subprocess.check_output(["git", "show", f"{ref}:{path}"]).decode("utf-8")
    raise RuntimeError(f"None of these paths exist in {ref}: {candidates}")


def write(path: str, content: str) -> None:
    target = ROOT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8", newline="")


def copy_custom(path: str, *fallbacks: str) -> None:
    write(path, show(CUSTOM, path, *fallbacks))


def copy_upstream(path: str) -> None:
    write(path, show(TARGET, path))


# Keep the upstream native journal lock resource and the fork's Bot Studio resources.
path = "config/electron-builder.config.cjs"
s = (ROOT / path).read_text(encoding="utf-8")
replacement = """  {
    from: 'resources/bot-studio',
    to: 'bot-studio',
    filter: ['launch.py', 'conversation.py', 'README.md', 'SELF-HOSTED-zh.md', 'LICENSE', 'studio/**/*.py', 'studio/web/*']
  },
  {
    from: `${journalFileLockBuildDir}/\\${arch}`,
    to: 'bin',
    filter: ['journal-file-lock', 'journal-file-lock.exe']
  },
"""
s, count = re.subn(
    r"(?ms)^<<<<<<< [^\n]+\n.*?^>>>>>>> [^\n]+\n",
    replacement,
    s,
    count=1,
)
if count != 1:
    raise RuntimeError("Could not resolve electron-builder commonExtraResources conflict")
if "allowToChangeInstallationDirectory: true" not in s:
    s = s.replace(
        "  nsis: {\n    artifactName: 'orca-windows-setup.${ext}',",
        "  nsis: {\n    artifactName: 'orca-windows-setup.${ext}',\n    oneClick: false,\n    allowToChangeInstallationDirectory: true,",
    )
write(path, s)

# Self-hosted deployments must explicitly configure the Artifact API origin.
s = show(CUSTOM, "src/main/artifacts/artifact-cloud-config.ts")
s = s.replace("'../../shared/cloud-service-url'", "'../../shared/network/cloud-service-url'")
write("src/main/artifacts/artifact-cloud-config.ts", s)

# Keep the newer upstream connector runtime, but require an operator-owned connector URL.
s = show(TARGET, "src/main/connector-cloud/connector-cloud-install.ts")
needle = "  const environment = getAppEnvironment()\n"
insert = (
    "  const environment = getAppEnvironment()\n"
    "  const origin = resolveConnectorOrigin(process.env, environment.isPackaged())\n"
    "  if (!origin) {\n"
    "    return null\n"
    "  }\n"
)
if "const origin = resolveConnectorOrigin" not in s:
    if needle not in s:
        raise RuntimeError("Connector install insertion point not found")
    s = s.replace(needle, insert, 1)
s = s.replace(
    "origin: resolveConnectorOrigin(process.env, environment.isPackaged()),",
    "origin,",
)
write("src/main/connector-cloud/connector-cloud-install.ts", s)

s = show(CUSTOM, "src/main/connector-cloud/connector-origin.ts")
s = s.replace("'../../shared/cloud-service-url'", "'../../shared/network/cloud-service-url'")
write("src/main/connector-cloud/connector-origin.ts", s)

# Feedback uses a self-hosted HTTPS endpoint, while retaining the upstream module layout.
s = show(
    CUSTOM,
    "src/main/ipc/feedback-request.ts",
    "src/main/ipc/feedback/feedback-request.ts",
)
s = s.replace(
    "'../../shared/feedback-submit-contract'",
    "'../../../shared/feedback/feedback-submit-contract'",
)
write("src/main/ipc/feedback/feedback-request.ts", s)

# Keep the upstream app-environment implementation and fork-specific no-default policy.
profile_test = '''import { afterEach, describe, expect, it } from 'vitest'
import { installFakeAppEnvironment } from '../../../../config/scripts/test-runtime/environment/vitest-host-ports-setup'
import { hasAppEnvironment } from '../../../shared/app-lifecycle/app-environment'
import { resolveConnectorOrigin } from '../../connector-cloud/connector-origin'
import {
  allowsPlaintextOrcaCloudSession,
  getOrcaCloudAuthConfig,
  getOrcaPushGatewayUrl,
  isOrcaCloudDevAuthEnabled
} from './profile-cloud-auth-config'

const DEV_OVERRIDES = {
  ORCA_CLOUD_API_URL: 'http://127.0.0.1:8787',
  ORCA_CLOUD_CLIENT_ID: 'local-client',
  ORCA_CLOUD_DEV_AUTH: '1',
  ORCA_CLOUD_ALLOW_PLAINTEXT_SESSION: '1'
}

describe('operator-configured Orca cloud endpoints', () => {
  afterEach(() => installFakeAppEnvironment())

  it('does not enable public cloud services by default in a packaged desktop', () => {
    installFakeAppEnvironment({ isPackaged: () => true })
    expect(getOrcaCloudAuthConfig({})).toMatchObject({ configured: false })
    expect(resolveConnectorOrigin({}, true)).toBeNull()
    expect(getOrcaPushGatewayUrl({}, true)).toBeNull()
  })

  it('routes credentials, connector, and push traffic to the operator deployment', () => {
    const env = {
      ORCA_CLOUD_API_URL: 'https://login.example.test',
      ORCA_CLOUD_CLIENT_ID: 'desktop',
      ORCA_RELAY_URL: 'https://relay.example.test',
      ORCA_CONNECTOR_URL: 'https://connector.example.test',
      ORCA_PUSH_GATEWAY_URL: 'https://push.example.test'
    }
    expect(getOrcaCloudAuthConfig(env, true)).toMatchObject({
      configured: true,
      config: {
        sessionEndpoint: 'https://login.example.test/v1/desktop/auth/session',
        relayDirectorUrl: 'https://relay.example.test'
      }
    })
    expect(resolveConnectorOrigin(env, true)).toBe('https://connector.example.test')
    expect(getOrcaPushGatewayUrl(env, true)).toBe('https://push.example.test')
  })

  it('refuses development auth and plaintext sessions in a packaged host', () => {
    installFakeAppEnvironment({ isPackaged: () => true })
    expect(isOrcaCloudDevAuthEnabled(DEV_OVERRIDES)).toBe(false)
    expect(allowsPlaintextOrcaCloudSession(DEV_OVERRIDES)).toBe(false)
    expect(getOrcaCloudAuthConfig(DEV_OVERRIDES)).toMatchObject({ configured: false })
    expect(getOrcaPushGatewayUrl({ ORCA_PUSH_GATEWAY_URL: 'http://127.0.0.1:9000' })).toBeNull()
  })

  it('allows loopback development overrides only in an unpackaged host', () => {
    installFakeAppEnvironment({ isPackaged: () => false })
    expect(isOrcaCloudDevAuthEnabled(DEV_OVERRIDES)).toBe(true)
    expect(allowsPlaintextOrcaCloudSession(DEV_OVERRIDES)).toBe(true)
    expect(getOrcaCloudAuthConfig(DEV_OVERRIDES)).toMatchObject({
      configured: true,
      config: { apiBaseUrl: 'http://127.0.0.1:8787', clientId: 'local-client' }
    })
    expect(getOrcaCloudAuthConfig({})).toMatchObject({ configured: false })
  })

  it('reads as unpackaged when no app environment is installed', () => {
    Reflect.deleteProperty(globalThis, Symbol.for('orca.host.appEnvironment'))
    expect(hasAppEnvironment()).toBe(false)
    expect(isOrcaCloudDevAuthEnabled(DEV_OVERRIDES)).toBe(true)
    expect(getOrcaCloudAuthConfig({})).toMatchObject({ configured: false })
  })
})
'''
write("src/main/orca-profiles/cloud-auth/profile-cloud-auth-config.test.ts", profile_test)

# Catalog/update endpoints remain disabled until the operator sets ORCA_PUBLIC_SITE_URL.
copy_custom("src/main/plugins/catalog/plugin-install-stats-service.ts")
copy_custom("src/main/plugins/catalog/plugin-kill-list-service.ts")

# Keep current upstream startup imports and runtime lifecycle; add the two Bot Studio IPC handlers.
s = show(TARGET, "src/main/startup/main-process-ipc-bootstrap.ts")
if "registerBotStudioIpc" not in s:
    s = s.replace(
        "import { ipcMain } from 'electron'\n",
        "import { ipcMain } from 'electron'\n"
        "import { registerBotTerminalIpc } from '../bot-studio/native-terminal'\n"
        "import { registerBotStudioIpc } from '../bot-studio/service'\n",
        1,
    )
    s = s.replace(
        "export function registerMainProcessIpcHandlers(): void {\n",
        "export function registerMainProcessIpcHandlers(): void {\n"
        "  registerBotTerminalIpc(() => state.mainWindow?.webContents)\n"
        "  registerBotStudioIpc()\n",
        1,
    )
write("src/main/startup/main-process-ipc-bootstrap.ts", s)

copy_custom("src/main/updater/nudges/nudge-campaign.ts")
s = show(CUSTOM, "src/main/updater/releases/updater-changelog.ts")
s = s.replace(
    "'../../../shared/update-status-types'",
    "'../../../shared/updater/update-status-types'",
)
write("src/main/updater/releases/updater-changelog.ts", s)

# Preload: preserve all upstream API reorganizations and expose Bot Studio's two bridges.
s = show(TARGET, "src/preload/api-types.ts")
if "import type { BotTerminalApi }" not in s:
    s = s.replace(
        "import type { PlainSshTerminalApi } from './api/terminal/plain-ssh-terminal-bridge'\n",
        "import type { PlainSshTerminalApi } from './api/terminal/plain-ssh-terminal-bridge'\n"
        "import type { BotTerminalApi } from '../shared/bot-terminal'\n",
    )
if "botStudio: { request(path: string" not in s:
    s = s.replace(
        "export type PreloadApi = {\n  app: AppApi\n",
        "export type PreloadApi = {\n  app: AppApi\n"
        "  botStudio: { request(path: string, body?: Record<string, unknown>): Promise<unknown> }\n",
    )
if "botTerminal?: BotTerminalApi" not in s:
    s = s.replace(
        "  plainSsh?: PlainSshTerminalApi\n",
        "  plainSsh?: PlainSshTerminalApi\n  botTerminal?: BotTerminalApi\n",
    )
write("src/preload/api-types.ts", s)

s = show(TARGET, "src/preload/index.ts")
if "import { botTerminalApi }" not in s:
    s = s.replace(
        "import { plainSshTerminalApi } from './api/terminal/plain-ssh-terminal-bridge'\n",
        "import { plainSshTerminalApi } from './api/terminal/plain-ssh-terminal-bridge'\n"
        "import { botTerminalApi } from './api/bot-terminal'\n",
    )
if "botStudio: { request:" not in s:
    s = s.replace(
        "const api = {\n  app: appApi,\n",
        "const api = {\n  app: appApi,\n"
        "  botStudio: { request: (path, body) => ipcRenderer.invoke('botStudio:request', path, body) },\n",
    )
if "botTerminal: botTerminalApi" not in s:
    s = s.replace(
        "  plainSsh: plainSshTerminalApi,\n",
        "  plainSsh: plainSshTerminalApi,\n  botTerminal: botTerminalApi,\n",
    )
write("src/preload/index.ts", s)

# Keep the upstream App Rail and add Bot Studio navigation to the sidebar.
s = show(
    TARGET,
    "src/renderer/src/components/sidebar/chrome/SidebarNav.tsx",
    "src/renderer/src/components/sidebar/SidebarNav.tsx",
)
s = s.replace(
    "import { BookOpen, CalendarClock, EyeOff, Files, Search, Smartphone } from 'lucide-react'",
    "import { BookOpen, Bot, CalendarClock, EyeOff, Files, Search, Smartphone, Workflow } from 'lucide-react'",
)
if "const recordViewVisit" not in s:
    s = s.replace(
        "  const openAutomationsPage = useAppStore((s) => s.openAutomationsPage)\n",
        "  const openAutomationsPage = useAppStore((s) => s.openAutomationsPage)\n"
        "  const setActiveView = useAppStore((s) => s.setActiveView)\n"
        "  const recordViewVisit = useAppStore((s) => s.recordViewVisit)\n",
    )
if "window.api?.botStudio" not in s:
    anchor = """      {appRailVisible ? null : (
        <React.Suspense fallback={null}>
          <LazySidebarTaskNavButton />
        </React.Suspense>
      )}
"""
    block = """      {window.api?.botStudio ? (
        <>
          {([
            { view: 'bots', label: '创建 Bot', Icon: Bot },
            { view: 'bot-workflows', label: '工作流', Icon: Workflow }
          ] as const).map(({ view, label, Icon }) => (
            <button
              key={view}
              type="button"
              onClick={() => {
                recordViewVisit(view)
                setActiveView(view)
              }}
              aria-current={activeView === view ? 'page' : undefined}
              className={cn(
                'flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-[13px] font-medium tracking-tight transition-colors',
                activeView === view
                  ? 'bg-worktree-sidebar-accent text-worktree-sidebar-accent-foreground'
                  : 'text-worktree-sidebar-foreground/60 hover:bg-worktree-sidebar-foreground/8'
              )}
            >
              <Icon className={cn('size-4 shrink-0', activeView !== view && SIDEBAR_NAV_DIMMED_ICON_CLASS_NAME)} strokeWidth={activeView === view ? 2.25 : 1.75} />
              <span className="flex-1">{label}</span>
            </button>
          ))}
        </>
      ) : null}
"""
    if anchor not in s:
        raise RuntimeError("Sidebar Bot Studio navigation insertion point not found")
    s = s.replace(anchor, anchor + block, 1)
write("src/renderer/src/components/sidebar/chrome/SidebarNav.tsx", s)

# Back/Forward supports every top-level view except Tasks, while preserving Automations focus.
s = show(TARGET, "src/renderer/src/lib/workspace/activation/worktree-nav-view-history-replay.ts")
old = """  if (entry === 'automations' || entry === 'artifacts' || entry === 'skills') {
    if (entry === 'automations') {
      // Why: Back/Forward is a user navigation; the page focuses its title once it settles.
      useAppStore.setState({ automationsPageFocusTitleOnOpen: true })
    }
    useAppStore.getState().setActiveView(entry)
    return
  }
"""
new = """  if (typeof entry === 'string' && entry !== 'tasks') {
    if (entry === 'automations') {
      // Why: Back/Forward is a user navigation; the page focuses its title once it settles.
      useAppStore.setState({ automationsPageFocusTitleOnOpen: true })
    }
    useAppStore.getState().setActiveView(entry)
    return
  }
"""
if old not in s:
    raise RuntimeError("Worktree navigation history branch not found")
s = s.replace(old, new, 1)
write("src/renderer/src/lib/workspace/activation/worktree-nav-view-history-replay.ts", s)

# The shared TopLevelView union is the single source of truth for persisted history.
s = show(TARGET, "src/renderer/src/store/slices/ui/ui-slice-contract-core.ts")
s, count = re.subn(
    r"export type UiViewHistory =\n(?:  \| '[^']+'\n)+",
    "export type UiViewHistory = TopLevelView\n",
    s,
    count=1,
)
if count != 1:
    raise RuntimeError("UiViewHistory union not found")
write("src/renderer/src/store/slices/ui/ui-slice-contract-core.ts", s)

# Bot Studio UI imports follow the upstream execution-host module move.
for path in (
    "src/renderer/src/components/bot-studio/BotProfileEditor.tsx",
    "src/renderer/src/components/bot-studio/BotStudioPage.tsx",
):
    s = show(CUSTOM, path)
    s = s.replace(
        "'../../../../shared/execution-host'",
        "'../../../../shared/execution-host/execution-host'",
    )
    write(path, s)

# Operator-controlled public-site URL helper follows the upstream network module move.
s = show(CUSTOM, "src/main/orca-profiles/cloud-auth/public-site-url.ts")
s = s.replace(
    "'../../../shared/cloud-service-url'",
    "'../../../shared/network/cloud-service-url'",
)
write("src/main/orca-profiles/cloud-auth/public-site-url.ts", s)

# Retain the fork-owned regression tests, relocating feedback tests beside the moved module.
copy_custom("src/main/artifacts/artifact-cloud-config.test.ts")
copy_custom("src/main/plugins/catalog/plugin-kill-list-service.test.ts")
copy_custom("src/main/skills/cloud/skill-cloud-package-service.test.ts")
copy_custom("src/main/updater/nudges/nudge-campaign.test.ts")
feedback_test = show(CUSTOM, "src/main/ipc/feedback.test.ts")
ownership_test = show(CUSTOM, "src/main/ipc/feedback-request-ownership.test.ts")
write("src/main/ipc/feedback/feedback.test.ts", feedback_test)
write("src/main/ipc/feedback/feedback-request-ownership.test.ts", ownership_test)
for stale in (
    "src/main/ipc/feedback.test.ts",
    "src/main/ipc/feedback-request-ownership.test.ts",
    "src/main/ipc/feedback-request.ts",
    "src/shared/rpc-contract/client-ui-params.ts",
):
    p = ROOT / stale
    if p.exists():
        p.unlink()

# The RPC contract moved; add Bot Studio views to its new location.
s = show(TARGET, "src/shared/rpc-contract/client-ui/client-ui-params.ts")
needle = "      'artifacts',\n      'mobile'\n"
if needle not in s:
    raise RuntimeError("New TopLevelViewSchema insertion point not found")
s = s.replace(
    needle,
    "      'artifacts',\n      'bots',\n      'bot-workflows',\n      'mobile'\n",
    1,
)
write("src/shared/rpc-contract/client-ui/client-ui-params.ts", s)

# Normalize all remaining renamed shared-module imports.
for path, old, new in (
    ("src/main/runtime/push/push-gateway-origin.ts", "'../../../shared/cloud-service-url'", "'../../../shared/network/cloud-service-url'"),
    ("src/main/orca-profiles/cloud-auth/profile-cloud-auth-config.ts", "'../../../shared/cloud-service-url'", "'../../../shared/network/cloud-service-url'"),
    ("src/main/artifacts/artifact-cloud-config.ts", "'../../shared/cloud-service-url'", "'../../shared/network/cloud-service-url'"),
):
    p = ROOT / path
    if p.exists():
        s = p.read_text(encoding="utf-8").replace(old, new)
        p.write_text(s, encoding="utf-8", newline="")

# Ensure no conflict markers or stale moved modules survive.
for directory, dirnames, filenames in os.walk(ROOT):
    dirnames[:] = [name for name in dirnames if name not in {".git", "node_modules", ".pnpm-store", "dist", "build"}]
    for filename in filenames:
        p = Path(directory) / filename
        if p.suffix in {".ts", ".tsx", ".js", ".cjs"}:
            content = p.read_text(encoding="utf-8", errors="replace")
            if re.search(r"(?m)^(<<<<<<<|=======|>>>>>>>)", content):
                raise RuntimeError(f"Unresolved conflict marker in {p}")