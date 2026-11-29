import { ipcRenderer } from 'electron'
import type { BotTerminalApi, BotTerminalEvent } from '../../shared/bot-terminal'

export const botTerminalApi: BotTerminalApi = {
  open: (request) => ipcRenderer.invoke('botTerminal:open', request),
  write: (id, data) => ipcRenderer.send('botTerminal:input', id, data),
  resize: (id, cols, rows) => ipcRenderer.send('botTerminal:resize', id, cols, rows),
  ack: (id, chars) => ipcRenderer.send('botTerminal:ack', id, chars),
  onEvent: (callback) => {
    const listener = (_: Electron.IpcRendererEvent, payload: BotTerminalEvent): void =>
      callback(payload)
    ipcRenderer.on('botTerminal:event', listener)
    return () => ipcRenderer.removeListener('botTerminal:event', listener)
  }
}
