// @vitest-environment happy-dom
import { act, render } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import type {
  BotTerminalApi,
  BotTerminalEvent,
  BotTerminalOpen
} from '../../../../shared/bot-terminal'
import { BotConversation } from './BotConversation'

vi.mock('@/store', () => ({ useAppStore: { getState: () => ({ settings: null }), subscribe: () => () => {} } }))
vi.mock('@/components/standalone-terminal/rendering/preview-terminal-options', () => ({
  buildPreviewTerminalOptions: () => ({})
}))
vi.mock('@/components/standalone-terminal/open-standalone-terminal', () => ({
  openStandaloneTerminal: ({
    container,
    sendInput
  }: {
    container: HTMLElement
    sendInput: (data: string) => boolean
  }) => {
    container.addEventListener('keypress', (event) => sendInput(event.key))
    return {
      terminal: { cols: 90, rows: 25, focus() {}, loadAddon() {}, onResize() {} },
      write: (data: string, parsed: { onDone: () => void }) => {
        container.append(document.createTextNode(data))
        parsed.onDone()
      },
      dispose() {}
    }
  }
}))

it('reattaches the selected bot and keeps background output and typed input on their original sessions', async () => {
  const listeners = new Set<(event: BotTerminalEvent) => void>()
  const ids = new Map<string, string>()
  const api: BotTerminalApi = {
    open: async ({ botId, sessionId }: BotTerminalOpen) => {
      ids.set(botId, sessionId)
    },
    write: vi.fn(),
    ack: vi.fn(),
    resize: vi.fn(),
    onEvent: (callback) => {
      listeners.add(callback)
      return () => {
        listeners.delete(callback)
      }
    }
  }
  Object.defineProperty(window, 'api', {
    configurable: true,
    value: {
      botTerminal: api,
      platform: { get: () => ({ platform: 'win32', osRelease: '10.0.22631' }) }
    }
  })
  const writer = { id: 'a'.repeat(32), name: '文稿', provider: 'codex' }
  const editor = { id: 'b'.repeat(32), name: '校对', provider: 'codex' }
  const main = render(<BotConversation bot={writer} />)
  await act(async () => {})
  const firstId = ids.get(writer.id)!
  main.rerender(<BotConversation bot={editor} />)
  await act(async () => {})
  const secondId = ids.get(editor.id)!
  expect(secondId).not.toBe(firstId)
  for (const callback of listeners) {
    callback({ sessionId: firstId, kind: 'output', data: 'writer-private' })
    callback({ sessionId: secondId, kind: 'output', data: 'editor-private' })
  }
  expect(main.container.textContent).toBe('editor-private')
  main.unmount()
  const workflow = render(<BotConversation bot={writer} />)
  await act(async () => {})
  expect(workflow.container.textContent).toBe('writer-private')
  workflow.getByText('writer-private').dispatchEvent(new KeyboardEvent('keypress', { key: '好' }))
  expect(api.write).toHaveBeenCalledWith(firstId, '好')
  expect(ids.get(writer.id)).toBe(firstId)
})
