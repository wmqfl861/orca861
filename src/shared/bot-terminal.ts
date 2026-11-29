export type BotTerminalEvent =
  | { sessionId: string; kind: 'output'; data: string }
  | { sessionId: string; kind: 'exit'; code: number }

export type BotTerminalOpen = {
  botId: string
  sessionId: string
  cols: number
  rows: number
  fresh: boolean
}

export type BotTerminalApi = {
  open: (request: BotTerminalOpen) => Promise<void>
  write: (sessionId: string, data: string) => void
  resize: (sessionId: string, cols: number, rows: number) => void
  ack: (sessionId: string, chars: number) => void
  onEvent: (callback: (event: BotTerminalEvent) => void) => () => void
}
