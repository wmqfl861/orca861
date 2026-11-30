import { useLayoutEffect, useRef, useState } from 'react'
import { FitAddon } from '@xterm/addon-fit'
import { createNonSecureContextUuid as createBrowserUuid } from '../../../../shared/identifiers/non-secure-context-uuid'
import { TerminalKittyKeyboardModeTracker } from '../../../../shared/terminal/protocol/input-modes/terminal-kitty-keyboard-mode-tracker'
import { useAppStore } from '@/store'
import { Button } from '@/components/ui/button'
import { openStandaloneTerminal } from '@/components/standalone-terminal/open-standalone-terminal'
import {
  buildPreviewAppearanceOptions,
  buildPreviewTerminalOptions
} from '@/components/standalone-terminal/rendering/preview-terminal-options'
import { composeActiveTerminalTheme } from '@/components/terminal-pane/appearance/terminal-appearance'
import { resolveEffectiveTerminalAppearance } from '@/lib/terminal/appearance/terminal-theme'

import { resolveTerminalMinimumContrastRatio } from '../../../../shared/terminal-themes/terminal-contrast-correction'

type Bot = { id: string; name: string; provider: string }
type Status = { ended: boolean; message: string }

function openConversation(bot: Bot, parent: HTMLDivElement, fresh: boolean) {
  const api = window.api.botTerminal
  if (!api) {
    throw new Error('请在 Orca 桌面主窗口中打开 Bot 对话。')
  }
  const sessionId = createBrowserUuid()
  const element = document.createElement('div')
  element.className = 'h-full w-full'
  parent.replaceChildren(element)
  const settings = useAppStore.getState().settings
  const platform = window.api.platform.get()
  const windows = platform.platform === 'win32'
  const input = {
    hostPlatform: platform.platform,
    localWindowsConpty: windows,
    osRelease: platform.osRelease,
    windowsShiftEnterEncoding: 'alt-enter' as const,
    ctrlEnterCsiU: false,
    kittyKeyboardAdvertised: !windows
  }
  const colorScheme = window.matchMedia('(prefers-color-scheme: dark)')
  const dark = colorScheme.matches
  const appearance = settings ? resolveEffectiveTerminalAppearance(settings, dark) : null
  const mode = settings?.terminalMacOptionAsAlt
  let macAlt = mode && mode !== 'auto' ? mode : 'false'
  let status: Status = { ended: false, message: '正在启动 Agent…' }
  const subscribers = new Set<(next: Status) => void>()
  const setStatus = (next: Status): void => {
    status = next
    for (const fn of subscribers) {
      fn(next)
    }
  }
  const view = openStandaloneTerminal({
    container: element,
    options: buildPreviewTerminalOptions({
      settings,
      terminalInput: input,
      macOptionIsMeta: macAlt === 'true',
      theme: appearance && settings ? composeActiveTerminalTheme(appearance.theme, settings) : null,
      themeMode: appearance?.mode ?? (dark ? 'dark' : 'light'),
      cols: 80,
      rows: 24,
      scrollback: 5000
    }),
    sessionKey: sessionId,
    kittyKeyboardModes: new TerminalKittyKeyboardModeTracker({ kittyKeyboard: !windows }),
    sendInput: (data) => {
      if (status.ended) {
        return false
      }
      api.write(sessionId, data)
      return true
    },
    answersQueries: true,
    getSettings: () => useAppStore.getState().settings,
    getMacOptionAsAlt: () => macAlt,
    getTerminalInput: () => input
  })
  if (!view) {
    throw new Error('无法打开终端。')
  }
  const fit = new FitAddon()
  view.terminal.loadAddon(fit)
  const resize = (): void => {
    if (!element.isConnected || !element.clientWidth || !element.clientHeight) {
      return
    }
    fit.fit()
  }
  let lastSettings = settings
  let lastDark = dark
  const syncAppearance = (): void => {
    const next = useAppStore.getState().settings
    if (!next || (next === lastSettings && colorScheme.matches === lastDark)) {
      return
    }
    lastSettings = next
    lastDark = colorScheme.matches
    const palette = resolveEffectiveTerminalAppearance(next, lastDark)
    const theme = composeActiveTerminalTheme(palette.theme, next)
    const option = next.terminalMacOptionAsAlt
    macAlt = option && option !== 'auto' ? option : 'false'
    Object.assign(view.terminal.options, buildPreviewAppearanceOptions(next, macAlt === 'true'), {
      theme: theme ?? {},
      minimumContrastRatio: resolveTerminalMinimumContrastRatio(
        theme?.background,
        palette.mode,
        next.terminalMinimumContrastRatio
      )
    })
    resize()
  }
  resize()
  view.terminal.onResize(({ cols, rows }) => {
    if (!status.ended) {
      api.resize(sessionId, cols, rows)
    }
  })
  const unsubscribe = api.onEvent((event) => {
    if (event.sessionId !== sessionId) {
      return
    }
    if (event.kind === 'output') {
      view.write(event.data, { live: true, onDone: () => api.ack(sessionId, event.data.length) })
    } else {
      unsubscribe()
      setStatus({
        ended: true,
        message:
          event.code === 0 ? '会话已结束。' : `Agent 已退出（${event.code}），请查看终端提示。`
      })
    }
  })
  void api
    .open({ botId: bot.id, sessionId, cols: view.terminal.cols, rows: view.terminal.rows, fresh })
    .then(() => {
      if (!status.ended) {
        setStatus({ ended: false, message: '' })
      }
    })
    .catch((cause: unknown) => {
      unsubscribe()
      setStatus({ ended: true, message: cause instanceof Error ? cause.message : String(cause) })
    })
  return {
    element,
    attach(host: HTMLDivElement, listener: (next: Status) => void) {
      if (element.parentElement !== host) {
        host.replaceChildren(element)
      }
      subscribers.add(listener)
      listener(status)
      const observer = new ResizeObserver(resize)
      observer.observe(host)
      const stopSettings = useAppStore.subscribe(syncAppearance)
      colorScheme.addEventListener('change', syncAppearance)
      syncAppearance()
      resize()
      view.terminal.focus()
      return () => {
        observer.disconnect()
        stopSettings()
        colorScheme.removeEventListener('change', syncAppearance)
        subscribers.delete(listener)
        element.remove()
      }
    },
    dispose() {
      unsubscribe()
      view.dispose()
      element.remove()
    }
  }
}

// A single emulator per bot consumes PTY output even while another tab is visible.
const chats = new Map<string, ReturnType<typeof openConversation>>()

export function BotConversation({ bot }: { bot: Bot }): React.JSX.Element {
  const container = useRef<HTMLDivElement>(null)
  const [status, setStatus] = useState<Status>({ ended: false, message: '' })
  const [retry, setRetry] = useState({ count: 0, fresh: false })
  const { id, name, provider } = bot
  useLayoutEffect(() => {
    const host = container.current
    if (!host) {
      return
    }
    try {
      let conversation = chats.get(id)
      if (!conversation) {
        conversation = openConversation({ id, name, provider }, host, retry.fresh)
        chats.set(id, conversation)
      }
      return conversation.attach(host, setStatus)
    } catch (cause) {
      setStatus({ ended: true, message: cause instanceof Error ? cause.message : String(cause) })
      return undefined
    }
  }, [id, name, provider, retry])
  const reopen = (fresh: boolean): void => {
    chats.get(id)?.dispose()
    chats.delete(id)
    setRetry((old) => ({ count: old.count + 1, fresh }))
  }
  return (
    <section
      className="flex h-full min-h-0 flex-1 flex-col"
      aria-label={`${name} 的 ${provider} 原生对话`}
    >
      {status.message && (
        <div className="flex flex-wrap items-center gap-2 border-b px-4 py-2 text-xs" role="status">
          <span>{status.message}</span>
          {status.ended && (
            <>
              <Button size="sm" variant="outline" onClick={() => reopen(false)}>
                继续上次对话
              </Button>
              <Button size="sm" variant="ghost" onClick={() => reopen(true)}>
                新建对话
              </Button>
            </>
          )}
        </div>
      )}
      <div ref={container} className="min-h-0 flex-1 overflow-hidden" />
    </section>
  )
}
