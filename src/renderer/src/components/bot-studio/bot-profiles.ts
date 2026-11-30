export const providerNames = {
  codex: 'Codex',
  claude: 'Claude Code',
  zcode: 'ZCode',
  opencode: 'OpenCode'
} as const

export type Provider = keyof typeof providerNames
export type BotProfile = {
  id: string
  name: string
  role?: string
  provider: Provider
  instructions: string
  permission_mode: 'review' | 'work'
  profile_path: string
  workspace: string
}
export type BotInventory = {
  bots: BotProfile[]
  capabilities: Record<Provider, { installed: boolean; reason: string }>
  runs: { id: string; task: string; plan: { title: string }; status: string }[]
}

export async function botRequest<T>(path: string, body?: Record<string, unknown>): Promise<T> {
  return (await window.api.botStudio.request(path, body)) as T
}

export function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}


export async function runBotStudioAction(
  onStart: () => void,
  action: () => Promise<void>,
  onError: (error: unknown) => void,
  onFinish: () => void
): Promise<void> {
  onStart()
  try {
    await action()
  } catch (error) {
    onError(error)
  } finally {
    onFinish()
  }
}
