import { app, ipcMain } from 'electron'
import { spawnProcess } from '@orca/process-host'
import { existsSync } from 'node:fs'
import { join } from 'node:path'
import { createInterface } from 'node:readline'
import { mainProcessState } from '../startup/main-process-state'

type Connection = { origin: string; cookie: string }
let connection: Promise<Connection> | undefined

function startService(onClose: () => void): Promise<Connection> {
  const folder = app.isPackaged
    ? join(process.resourcesPath, 'bot-studio')
    : join(app.getAppPath(), 'resources', 'bot-studio')
  const embedded = join(folder, 'python-runtime', 'python.exe')
  const program =
    process.env.ORCA_BOT_STUDIO_PYTHON ||
    (process.platform === 'win32' ? (existsSync(embedded) ? embedded : 'python') : 'python3')
  const child = spawnProcess({
    program,
    args: ['-B', join(folder, 'launch.py'), '--parent-stdin'],
    cwd: folder,
    stdio: ['pipe', 'pipe', 'pipe']
  })
  const stop = (): void => {
    child.stdin.end()
  }
  child.stdin.on('error', () => {})
  app.once('before-quit', stop)
  let diagnostic = ''
  child.stderr.on('data', (data: Buffer) => {
    diagnostic = (diagnostic + data.toString()).slice(-800)
  })
  child.once('close', () => {
    app.off('before-quit', stop)
    onClose()
  })
  return new Promise<string>((resolve, reject) => {
    const lines = createInterface({ input: child.stdout })
    const timer = setTimeout(() => {
      reject(new Error('Bot 服务启动超时。'))
      stop()
    }, 15000)
    child.once('error', () => {
      clearTimeout(timer)
      reject(new Error('无法启动 Bot 服务。请检查内置 Python 或 ORCA_BOT_STUDIO_PYTHON。'))
    })
    child.once('exit', () => {
      clearTimeout(timer)
      reject(new Error(diagnostic.trim() || 'Bot 服务已退出。'))
    })
    lines.once('line', (line) => {
      clearTimeout(timer)
      lines.close()
      if (/^http:\/\/127\.0\.0\.1:\d{1,5}\/enter\/[\w-]{32,100}$/.test(line)) {
        resolve(line)
      } else {
        reject(new Error('Bot 服务返回了无效的本地地址。'))
      }
    })
  })
    .then(async (entry) => {
      const response = await fetch(entry, { redirect: 'manual', signal: AbortSignal.timeout(5000) })
      const cookie = response.headers.get('set-cookie')?.split(';')[0]
      if (response.status !== 303 || !cookie || !/^studio_\d+=[\w-]+$/.test(cookie)) {
        throw new Error('无法连接本地 Bot 服务。')
      }
      return { origin: new URL(entry).origin, cookie }
    })
    .catch((error: unknown) => {
      stop()
      throw error
    })
}

function connect(): Promise<Connection> {
  if (!connection) {
    const clear = (): void => {
      if (connection === pending) {
        connection = undefined
      }
    }
    const pending = startService(clear)
    connection = pending
    void pending.catch(clear)
  }
  return connection
}

const id = '[0-9a-f]{32}'
const readRoute = new RegExp(`^/api/(?:state|overview|bots/${id}/resources|runs/${id}(?:/updates/[0-9]{1,10})?)$`)
const writeRoute = new RegExp(
  `^/api/(?:bots|workflows|bots/${id}/(?:edit|resources(?:/remove)?)|workflows/${id}/(?:edit|runs)|runs/${
    id
  }/(?:advance|continue|instructions|messages|stop|retry|review))$`
)

export function registerBotStudioIpc(): void {
  ipcMain.handle(
    'botStudio:request',
    async (event, path: unknown, body?: Record<string, unknown>) => {
      if (
        event.sender !== mainProcessState.mainWindow?.webContents ||
        !event.senderFrame ||
        event.senderFrame !== event.sender.mainFrame
      ) {
        throw new Error('仅 Orca 主窗口可访问 Bot 服务。')
      }
      const write = body !== undefined
      if (
        typeof path !== 'string' ||
        !(write ? writeRoute : readRoute).test(path) ||
        (write && (!body || typeof body !== 'object' || Array.isArray(body)))
      ) {
        throw new Error('无效的 Bot 服务请求。')
      }
      const payload = write ? JSON.stringify(body) : undefined
      if (payload && Buffer.byteLength(payload) > 512000) {
        throw new Error('请求内容过长。')
      }
      const { origin, cookie } = await connect()
      const response = await fetch(origin + path, {
        method: write ? 'POST' : 'GET',
        redirect: 'error',
        headers: { cookie, origin, 'Content-Type': 'application/json' },
        body: payload
      })
      const result: unknown = await response.json()
      if (!response.ok) {
        const message =
          result &&
          typeof result === 'object' &&
          'error' in result &&
          typeof result.error === 'string'
            ? result.error
            : `Bot 服务返回 ${response.status}`
        throw new Error(message)
      }
      return result
    }
  )
}
