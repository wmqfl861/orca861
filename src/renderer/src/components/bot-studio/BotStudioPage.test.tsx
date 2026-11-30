// @vitest-environment happy-dom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { TooltipProvider } from '@/components/ui/tooltip'
import BotStudioPage from './BotStudioPage'

vi.mock('@/store', () => ({
  useAppStore: { getState: () => ({ settings: null }), subscribe: () => () => {} }
}))
vi.mock('@/store/index', () => ({
  useAppStore: { getState: () => ({ settings: null }), subscribe: () => () => {} }
}))
vi.mock('@/components/standalone-terminal/rendering/preview-terminal-options', () => ({
  buildPreviewTerminalOptions: () => ({})
}))
vi.mock('@/components/standalone-terminal/open-standalone-terminal', () => ({
  openStandaloneTerminal: ({
    container,
    sendInput
  }: {
    container: HTMLElement
    sendInput: (data: string) => void
  }) => {
    const input = document.createElement('textarea')
    input.setAttribute('aria-label', 'Agent input')
    input.oninput = () => sendInput(input.value)
    container.appendChild(input)
    return {
      terminal: { cols: 80, rows: 24, onResize() {}, loadAddon() {}, focus() {} },
      dispose() {}
    }
  }
}))

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('routes roster clicks and workflow nodes to the same native input for one Bot, with a separate session for its Codex sibling', async () => {
  const state = {
    bots: [
      { id: 'bot-research', name: '研究员', provider: 'codex' },
      { id: 'bot-writer', name: '编辑', provider: 'codex' }
    ],
    capabilities: { codex: { installed: true } },
    workflows: [
      {
        id: 'weekly',
        title: '周报',
        stages: [{ kind: 'sequence', instruction: '编写周报', rounds: 1 }],
        participants: ['bot-research', 'bot-writer'],
        max_calls: 2,
        nodes: [
          { id: 'a', bot_id: 'bot-research', label: '研究员', stage: 0 },
          { id: 'b', bot_id: 'bot-writer', label: '编辑', stage: 0 }
        ]
      }
    ],
    runs: []
  }
  const recipients = new Map<string, string>()
  const delivered: [string | undefined, string][] = []
  vi.stubGlobal('api', {
    botStudio: { request: async () => state },
    platform: { get: () => ({ platform: 'win32', osRelease: '10.0.22631' }) },
    botTerminal: {
      open: async ({ botId, sessionId }: { botId: string; sessionId: string }) => {
        recipients.set(sessionId, botId)
      },
      onEvent: () => () => {},
      write: (sessionId: string, data: string) => delivered.push([recipients.get(sessionId), data])
    }
  })
  const page = (view: 'bots' | 'bot-workflows') => (
    <TooltipProvider>
      <BotStudioPage view={view} />
    </TooltipProvider>
  )
  const ui = render(page('bots'))
  fireEvent.click(await screen.findByRole('button', { name: '打开 编辑 的 Codex 对话' }))
  const writer = await screen.findByRole('textbox', { name: 'Agent input' })
  fireEvent.input(writer, { target: { value: '起草周报' } })
  ui.rerender(page('bot-workflows'))
  fireEvent.click(await screen.findByRole('button', { name: '与 研究员 对话' }))
  fireEvent.input(await screen.findByRole('textbox', { name: 'Agent input' }), {
    target: { value: '核实数据' }
  })
  fireEvent.click(screen.getByRole('button', { name: '返回工作流' }))
  fireEvent.click(await screen.findByRole('button', { name: '与 编辑 对话' }))
  await waitFor(() => expect(screen.getByRole('textbox', { name: 'Agent input' })).toBe(writer))
  fireEvent.input(writer, { target: { value: '继续编辑' } })
  expect(delivered).toEqual([
    ['bot-writer', '起草周报'],
    ['bot-research', '核实数据'],
    ['bot-writer', '继续编辑']
  ])
})

it('starts with all four providers and keeps a newly created Bot in the roster while configuring it', async () => {
  const saved = {
    id: 'saved-writer',
    name: '记录员',
    role: '记录会议',
    provider: 'codex',
    instructions: '',
    permission_mode: 'review',
    workspace: '',
    profile_path: ''
  }
  const capabilities = {
    codex: { installed: true },
    claude: { installed: false },
    opencode: { installed: false },
    zcode: { installed: false }
  }
  const request = vi.fn(async (path: string) => {
    if (path === '/api/bots') {
      return { bot: saved }
    }
    if (path.endsWith('/resources')) {
      return { resources: [] }
    }
    return { bots: [], workflows: [], runs: [], capabilities }
  })
  vi.stubGlobal('api', { botStudio: { request } })
  render(<BotStudioPage view="bots" />)
  for (const provider of ['Codex', 'Claude Code', 'OpenCode', 'ZCode']) {
    expect(await screen.findByRole('radio', { name: provider })).toBeTruthy()
  }
  fireEvent.change(screen.getByRole('textbox', { name: '名称' }), { target: { value: saved.name } })
  fireEvent.change(screen.getByRole('textbox', { name: '职责' }), { target: { value: saved.role } })
  fireEvent.click(screen.getByRole('button', { name: '仅创建' }))
  expect(await screen.findByRole('button', { name: '打开 记录员 的 Codex 对话' })).toBeTruthy()
  expect(screen.getByRole('button', { name: '配置与资源' }).getAttribute('aria-pressed')).toBe(
    'true'
  )
  expect(request).toHaveBeenCalledWith(
    '/api/bots',
    expect.objectContaining({ role: saved.role, name: saved.name })
  )
})
