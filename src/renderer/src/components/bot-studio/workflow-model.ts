export type WorkflowMember = {
  id: string
  name: string
  provider: string
}

export type Workflow = {
  id: string
  revision?: number
  title: string
  source: string
  participants: string[]
  max_calls: number
  stages: {
    kind: 'sequence' | 'discussion' | 'loop'
    rounds: number
    instruction: string
    stop_condition: string
    stop_token?: string
    bot_ids: string[]
  }[]
  nodes: { id: string; bot_id: string; label: string; stage: number }[]
}

export type WorkflowRun = {
  id: string
  workflow_id: string
  plan?: Omit<Workflow, 'id'>
  plan_revision?: number
  task: string
  status: 'running' | 'stopped' | 'needs_review' | 'completed' | 'failed' | 'interrupted'
  automatic?: boolean
  busy?: boolean
  stage_index: number
  round_index: number
  turn_index: number
  error?: string
  event_seq?: number
  discussion_pending?: { message_id: string; bot_id: string } | null
  events: {
    seq: number
    at?: string
    recipient?: string
    message_id?: string
    reply_to?: string
    context_seq?: number
    kind: 'bot' | 'system' | 'error' | 'direct' | 'user' | 'reply' | 'reply_error'
    text: string
    bot_id: string | null
    stage: number
    round: number
  }[]
}

export type WorkflowSummary = Pick<WorkflowRun, 'id' | 'workflow_id' | 'task' | 'status' | 'busy' | 'automatic'> & { event_seq: number }

export type WorkflowState = {
  bots: WorkflowMember[]
  workflows: Workflow[]
  runs: (WorkflowSummary | WorkflowRun)[]
}

export type OpenWorkflowBot = (botId: string, runId?: string) => void

export const agentNames: Record<string, string> = {
  codex: 'Codex',
  claude: 'Claude Code',
  opencode: 'OpenCode',
  zcode: 'ZCode'
}

export function memberLabel(bot: WorkflowMember, roster: WorkflowMember[]): string {
  return roster.some((other) => other.name === bot.name && other.id !== bot.id)
    ? `${bot.name} · ${bot.id.slice(0, 6)}`
    : bot.name
}
