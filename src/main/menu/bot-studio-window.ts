import { app, BrowserWindow, dialog, session } from 'electron'
import { spawnProcess } from '@orca/process-host'
import { randomUUID } from 'node:crypto'
import { existsSync } from 'node:fs'
import { join } from 'node:path'
import { createInterface } from 'node:readline'

let studioWindow: BrowserWindow | null = null
let launch: Promise<void> | null = null

export async function openBotStudio(): Promise<void> {
  if (studioWindow && !studioWindow.isDestroyed()) {
    studioWindow.focus()
    return
  }
  if (!launch) {
    launch = launchStudio()
      .catch((cause: unknown) => {
        dialog.showErrorBox('Bot Studio', cause instanceof Error ? cause.message : String(cause))
      })
      .finally(() => {
        launch = null
      })
  }
  await launch
}

async function launchStudio(): Promise<void> {
  const folder = app.isPackaged
    ? join(process.resourcesPath, 'bot-studio')
    : join(app.getAppPath(), 'resources', 'bot-studio')
  const embedded = join(folder, 'python-runtime', 'python.exe')
  const windowsPython = process.platform === 'win32' && existsSync(embedded) ? embedded : 'python'
  const program =
    process.env.ORCA_BOT_STUDIO_PYTHON || (process.platform === 'win32' ? windowsPython : 'python3')
  const child = spawnProcess({
    program,
    args: ['-B', join(folder, 'launch.py'), '--parent-stdin'],
    cwd: folder,
    stdio: ['pipe', 'pipe', 'pipe']
  })
  let recentError = ''
  child.stderr.on('data', (data: Buffer) => {
    recentError = (recentError + data.toString()).slice(-600)
  })
  const stop = (): void => {
    child.stdin.end()
  }
  child.stdin.on('error', () => {})
  app.once('before-quit', stop)
  try {
    const entry = await new Promise<URL>((resolve, reject) => {
      const lines = createInterface({ input: child.stdout })
      const timer = setTimeout(() => {
        reject(new Error('Bot Studio startup timed out.'))
        child.kill()
      }, 15000)
      const cleanup = (): void => {
        clearTimeout(timer)
        lines.close()
      }
      lines.once('line', (line) => {
        cleanup()
        if (!/^http:\/\/127\.0\.0\.1:\d{1,5}\/enter\/[\w-]{32,100}$/.test(line)) {
          reject(new Error('Invalid Bot Studio startup response.'))
          return
        }
        try {
          resolve(new URL(line))
        } catch {
          reject(new Error('Invalid local URL.'))
        }
      })
      child.once('error', () => {
        cleanup()
        reject(
          new Error('Cannot start Python 3.11+. Set ORCA_BOT_STUDIO_PYTHON to its executable.')
        )
      })
      child.once('exit', () => {
        cleanup()
        reject(new Error(recentError.trim() || 'Bot Studio exited during startup.'))
      })
    })
    const partition = session.fromPartition(`bot-studio-${randomUUID()}`)
    partition.setPermissionRequestHandler((_web, _permission, callback) => callback(false))
    partition.setPermissionCheckHandler(() => false)
    const win = new BrowserWindow({
      title: 'Bot Studio',
      width: 1280,
      height: 850,
      show: process.env.ORCA_BACKGROUND_LAUNCH !== '1',
      webPreferences: {
        session: partition,
        sandbox: true,
        nodeIntegration: false,
        contextIsolation: true
      }
    })
    studioWindow = win
    win.removeMenu()
    win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
    win.webContents.on('will-navigate', (event, target) => {
      if (!target.startsWith(`${entry.origin}/`)) {
        event.preventDefault()
      }
    })
    win.once('closed', () => {
      studioWindow = null
      stop()
    })
    child.once('exit', () => {
      if (!win.isDestroyed()) {
        win.destroy()
      }
    })
    await win.loadURL(entry.href)
  } catch (error) {
    stop()
    if (studioWindow && !studioWindow.isDestroyed()) {
      studioWindow.destroy()
    }
    throw error
  } finally {
    if (child.exitCode !== null) {
      app.off('before-quit', stop)
    } else {
      child.once('close', () => app.off('before-quit', stop))
    }
  }
}
