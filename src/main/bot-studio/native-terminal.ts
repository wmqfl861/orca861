import { app, ipcMain, type IpcMainEvent, type WebContents } from 'electron'
import { existsSync } from 'node:fs'
import { join } from 'node:path'
import type { IPty } from 'node-pty'
import type { BotTerminalEvent, BotTerminalOpen } from '../../shared/bot-terminal'
import { buildInheritedLocalPtyEnvironment } from '../providers/local-pty/local-pty-spawn-environment'
import {
  ensureNodePtySpawnHelperExecutable,
  spawnPtyExecutable
} from '../providers/local-pty/local-pty-executable-spawn'
import { destroyPtyProcess } from '../providers/local-pty/local-pty-termination'

function dimension(value: number, fallback: number): number {
  return Number.isSafeInteger(value) ? Math.max(2, Math.min(value, 800)) : fallback
}

type Session = { proc: IPty; unacked: number; paused: boolean; owner: WebContents }

export function registerBotTerminalIpc(getOwner: () => WebContents | undefined): void {
  const sessions = new Map<string, Session>()
  const byBot = new Map<string, string>()
  const stopOwner = (owner: WebContents): void => {
    for (const session of sessions.values()) {
      if (session.owner === owner) {
        try {
          if (session.paused) {
            session.proc.resume()
          }
          session.proc.kill()
        } catch {
          /* already exited */
        }
      }
    }
  }
  const owners = new WeakSet<WebContents>()
  const owned = (event: IpcMainEvent, id: string): Session | undefined => {
    const session = sessions.get(id)
    return session && session.owner === event.sender && event.senderFrame === event.sender.mainFrame
      ? session
      : undefined
  }
  ipcMain.handle('botTerminal:open', async (event, request: BotTerminalOpen) => {
    const sender = event.sender
    if (sender !== getOwner() || event.senderFrame !== sender.mainFrame) {
      throw new Error('仅限 Orca 主窗口。')
    }
    const { botId, sessionId, cols, rows, fresh } = request
    if (!/^[a-f0-9]{32}$/.test(botId) || !/^[a-f0-9-]{36}$/.test(sessionId)) {
      throw new Error('无效的 Bot 或会话。')
    }
    if (byBot.has(botId) || [...byBot.values()].includes(sessionId)) {
      throw new Error('这个 Bot 的对话已经打开。')
    }
    byBot.set(botId, sessionId)
    try {
      ensureNodePtySpawnHelperExecutable()
      const { spawn } = await import('node-pty')
      if (sender.isDestroyed() || event.senderFrame !== sender.mainFrame || sender !== getOwner()) {
        throw new Error('Orca 窗口已关闭。')
      }
      if (!owners.has(sender)) {
        owners.add(sender)
        sender.on('did-start-navigation', (navigation) => {
          if (navigation.isMainFrame && !navigation.isSameDocument) {
            stopOwner(sender)
          }
        })
        sender.on('render-process-gone', () => stopOwner(sender))
        sender.once('destroyed', () => stopOwner(sender))
      }
      const folder = app.isPackaged
        ? join(process.resourcesPath, 'bot-studio')
        : join(app.getAppPath(), 'resources', 'bot-studio')
      const embedded = join(folder, 'python-runtime', 'python.exe')
      const file =
        process.env.ORCA_BOT_STUDIO_PYTHON ||
        (process.platform === 'win32' ? (existsSync(embedded) ? embedded : 'python') : 'python3')
      const args = ['-B', '-X', 'utf8', join(folder, 'conversation.py'), botId]
      if (fresh === true) {
        args.push('--fresh')
      }
      const proc = spawnPtyExecutable({
        file,
        args,
        cwd: folder,
        env: buildInheritedLocalPtyEnvironment(undefined),
        ptySpawn: spawn,
        cols: dimension(cols, 80),
        rows: dimension(rows, 24)
      })
      const session = { proc, owner: sender, unacked: 0, paused: false }
      sessions.set(sessionId, session)
      const send = (payload: BotTerminalEvent): void => {
        if (!sender.isDestroyed()) {
          sender.send('botTerminal:event', payload)
        }
      }
      proc.onData((data) => {
        send({ kind: 'output', sessionId, data })
        session.unacked += data.length
        if (session.unacked > 524288 && !session.paused) {
          session.paused = true
          proc.pause()
        }
      })
      proc.onExit(({ exitCode }) => {
        sessions.delete(sessionId)
        byBot.delete(botId)
        destroyPtyProcess(proc, { alreadyKilled: true })
        send({ kind: 'exit', sessionId, code: exitCode })
      })
    } catch (error) {
      byBot.delete(botId)
      throw error
    }
  })
  ipcMain.on('botTerminal:input', (event, id: string, data: string) => {
    if (typeof data !== 'string' || data.length > 2 * 1024 * 1024) {
      return
    }
    try {
      owned(event, id)?.proc.write(data)
    } catch {
      /* exit raced input */
    }
  })
  ipcMain.on('botTerminal:resize', (event, id: string, cols: number, rows: number) => {
    try {
      owned(event, id)?.proc.resize(dimension(cols, 80), dimension(rows, 24))
    } catch {
      /* exit raced resize */
    }
  })
  ipcMain.on('botTerminal:ack', (event, id: string, count: number) => {
    const session = owned(event, id)
    if (!session || !Number.isSafeInteger(count) || count <= 0) {
      return
    }
    session.unacked = Math.max(0, session.unacked - count)
    if (session.paused && session.unacked < 131072) {
      session.paused = false
      try {
        session.proc.resume()
      } catch {
        /* exit raced acknowledgment */
      }
    }
  })
  app.once('before-quit', () => {
    const owner = getOwner()
    if (owner) {
      stopOwner(owner)
    }
  })
}
