import { Button } from '@/components/ui/button'
import { useClipboardTextCopyFeedback } from '@/hooks/clipboard/use-clipboard-text-copy-feedback'
import type { OpenWorkflowBot, WorkflowRun } from './workflow-model'

type JournalProps = {
  run: WorkflowRun
  label: (id: string | null) => string
  onOpenBot: OpenWorkflowBot
}

export function WorkflowOutput({ run, label }: Omit<JournalProps, 'onOpenBot'>) {
  const last = run.events.findLast((e) => e.kind === 'bot')
  const copy = useClipboardTextCopyFeedback(last?.text ?? '')
  if (!last || (run.status !== 'completed' && run.status !== 'needs_review')) {
    return null
  }
  return (
    <section className="studio-result" aria-label="最后一条 Bot 回复">
      <header>
        <h3>{run.status === 'needs_review' ? '待复核的回复' : '最后一条 Bot 回复'}</h3>
        <Button type="button" size="xs" variant="outline" onClick={() => void copy.copyText()}>
          {copy.status === 'copied' ? '已复制' : copy.status === 'failed' ? '重试复制' : '复制回复'}
        </Button>
      </header>
      <span className="studio-meta">
        {label(last.bot_id)} · 阶段 {last.stage + 1} · 第 {last.round} 轮
      </span>
      <p className="studio-output scrollbar-sleek" tabIndex={0}>
        {last.text}
      </p>
    </section>
  )
}

export function WorkflowJournal({ run, label, onOpenBot }: JournalProps) {
  const byStage = new Map<number, WorkflowRun['events']>()
  for (const event of run.events) {
    if (event.kind !== 'bot' && event.kind !== 'system' && event.kind !== 'error') {
      continue
    }
    const group = byStage.get(event.stage)
    if (group) {
      group.push(event)
    } else {
      byStage.set(event.stage, [event])
    }
  }
  if (!byStage.size) {
    return null
  }
  return (
    <div className="studio-journal">
      <h3>执行记录</h3>
      {Array.from(byStage, ([index, events]) => (
        <details
          key={index}
          className="studio-journal-group"
          open={index === run.stage_index && run.status !== 'completed'}
        >
          <summary>
            阶段 {index + 1}
            <span>{events.filter((e) => e.kind === 'bot').length} 条回复</span>
          </summary>
          {events.map((event) => (
            <article key={event.seq} className="studio-record">
              <header>
                {event.bot_id ? (
                  <Button
                    type="button"
                    size="xs"
                    variant="secondary"
                    onClick={() => event.bot_id && onOpenBot(event.bot_id, run.id)}
                  >
                    {label(event.bot_id)}
                  </Button>
                ) : (
                  <span className="studio-meta">工作流</span>
                )}
                <span className="studio-meta">第 {event.round} 轮</span>
              </header>
              <p className={event.kind === 'error' ? 'studio-record-error' : undefined}>
                {event.text}
              </p>
            </article>
          ))}
        </details>
      ))}
    </div>
  )
}
