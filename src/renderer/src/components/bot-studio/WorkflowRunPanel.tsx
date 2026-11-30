import { Play, Square, StepForward } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { Badge } from '@/components/ui/badge'
import { WorkflowSelect } from './WorkflowSelect'
import { WorkflowJournal, WorkflowOutput } from './WorkflowJournal'
import {
  memberLabel,
  type OpenWorkflowBot,
  type Workflow,
  type WorkflowMember,
  type WorkflowRun
} from './workflow-model'
import { runBotStudioAction } from './bot-profiles'

export const runLabels = {
  running: '等待执行',
  completed: '已完成',
  stopped: '已停止',
  interrupted: '意外中断',
  needs_review: '待人工复核',
  failed: '执行失败'
}

export function WorkflowRunPanel({
  run,
  workflow,
  bots,
  active,
  onUpdate,
  onOpenBot
}: {
  run: WorkflowRun
  workflow: Workflow
  bots: WorkflowMember[]
  active: boolean
  onUpdate: (r: WorkflowRun) => void
  onOpenBot: OpenWorkflowBot
}) {
  const [action, setAction] = useState('')
  const [stopping, setStopping] = useState(false)
  const [error, setError] = useState('')
  const [pollError, setPollError] = useState('')
  const [note, setNote] = useState('')
  const [target, setTarget] = useState(workflow.participants[0])
  const [sending, setSending] = useState(false)
  const [receipt, setReceipt] = useState('')
  const [reviewNote, setReviewNote] = useState('')
  const url = `/api/runs/${encodeURIComponent(run.id)}`
  const running = run.status === 'running'
  const waiting = run.busy || run.automatic || !!action
  const currentRun = useRef(run)
  useEffect(() => {
    currentRun.current = run
  }, [run])

  const stagesDone = run.status === 'completed' ? workflow.stages.length : run.stage_index
  const retryable = run.status === 'failed' || run.status === 'interrupted'
  const label = (id: string | null) => {
    const bot = bots.find((item) => item.id === id)
    return bot ? memberLabel(bot, bots) : id || '工作流'
  }

  useEffect(() => {
    if (!active) {
      return
    }
    let cancelled = false
    let timer: ReturnType<typeof setTimeout>
    async function refresh() {
      try {
        const base = currentRun.current
        const cursor = base.event_seq ?? base.events.at(-1)?.seq ?? 0
        const { run: delta } = (await window.api.botStudio.request(`${url}/updates/${cursor}`)) as {
          run: Pick<
            WorkflowRun,
            | 'id'
            | 'events'
            | 'event_seq'
            | 'status'
            | 'stage_index'
            | 'round_index'
            | 'turn_index'
            | 'busy'
            | 'automatic'
            | 'discussion_pending'
            | 'error'
          >
        }
        if (!cancelled) {
          setPollError('')
          if (
            delta.events.length ||
            delta.event_seq !== cursor ||
            delta.status !== base.status ||
            Boolean(delta.busy) !== Boolean(base.busy) ||
            Boolean(delta.automatic) !== Boolean(base.automatic) ||
            delta.discussion_pending?.message_id !== base.discussion_pending?.message_id
          ) {
            onUpdate({ ...base, ...delta, events: [...base.events, ...delta.events] })
          }
        }
      } catch (e) {
        if (!cancelled) {
          setPollError(String(e))
        }
      }
      if (!cancelled) {
        timer = setTimeout(
          refresh,
          currentRun.current.status === 'running' || currentRun.current.discussion_pending
            ? 750
            : 2500
        )
      }
    }
    timer = setTimeout(
      refresh,
      currentRun.current.status === 'running' || currentRun.current.discussion_pending ? 750 : 2500
    )
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [url, active, onUpdate])

  async function advance(mode: 'advance' | 'continue' | 'stop' | 'retry' | 'approve' | 'end') {
    await runBotStudioAction(
      () => {
        if (mode === 'stop') {
          setStopping(true)
        } else {
          setAction(mode)
        }
        setError('')
      },
      async () => {
        const review = mode === 'approve' || mode === 'end'
        const event_seq = run.event_seq ?? run.events.at(-1)?.seq ?? 0
        const body = review
          ? { decision: mode, note: reviewNote.trim(), event_seq }
          : mode === 'retry'
            ? { event_seq }
            : {}
        const data = (await window.api.botStudio.request(
          `${url}/${review ? 'review' : mode}`,
          body
        )) as {
          run: WorkflowRun
        }
        onUpdate(data.run)
      },
      (error) => setError(String(error)),
      () => {
        if (mode === 'stop') {
          setStopping(false)
        } else {
          setAction('')
        }
      }
    )
  }

  async function sendNote() {
    await runBotStudioAction(
      () => {
        setSending(true)
        setError('')
        setReceipt('')
      },
      async () => {
        await window.api.botStudio.request(`${url}/instructions`, {
          bot_id: target,
          message: note.trim()
        })
        setNote('')
        setReceipt(`指示已排队，将在 ${label(target)} 下次执行时单独发送。`)
      },
      (error) => setError(String(error)),
      () => setSending(false)
    )
  }

  return (
    <div className="space-y-4">
      <div role="status" className="flex flex-wrap items-center gap-2">
        <Badge variant="outline">{running && waiting ? '执行中' : runLabels[run.status]}</Badge>
        {(running || retryable || run.status === 'needs_review') && (
          <span className="text-xs text-muted-foreground">
            阶段 {run.stage_index + 1} · 第 {run.round_index + 1} 轮 ·{' '}
            {label(workflow.stages[run.stage_index]?.bot_ids[run.turn_index])}
          </span>
        )}
      </div>
      <div className="studio-run-progress">
        <span>
          已完成 {stagesDone} / {workflow.stages.length} 个阶段
        </span>
        <progress aria-label="已完成阶段" max={workflow.stages.length} value={stagesDone} />
      </div>
      <p className="whitespace-pre-wrap break-words text-sm">{run.task}</p>
      <WorkflowOutput run={run} label={label} />
      {retryable && (
        <section className="studio-decision">
          <h3>{run.status === 'interrupted' ? '执行中断' : '这一步未完成'}</h3>
          <p>{run.error || run.events.findLast((e) => e.kind === 'error')?.text}</p>
          <p className="studio-meta">重试会再次调用当前成员。若上次已写入文件，请先核对工作区。</p>
          <Button type="button" size="sm" disabled={waiting} onClick={() => void advance('retry')}>
            {action === 'retry' ? '正在重试…' : '重试当前步骤'}
          </Button>
        </section>
      )}
      {run.status === 'needs_review' && (
        <section className="studio-decision">
          <h3>处理人工复核</h3>
          <p>已达到本阶段的轮数上限。请核对回复与通过条件，再决定是否继续。</p>
          <p className="studio-review-condition">
            通过条件 · {workflow.stages[run.stage_index]?.stop_condition}
          </p>
          <Textarea
            aria-label="复核意见"
            placeholder="复核意见（选填）"
            maxLength={1000}
            disabled={waiting}
            value={reviewNote}
            onChange={(e) => setReviewNote(e.target.value)}
          />
          <div className="studio-editor-actions">
            <Button
              type="button"
              size="sm"
              disabled={waiting}
              onClick={() => void advance('approve')}
            >
              {run.stage_index + 1 === workflow.stages.length ? '通过并完成运行' : '通过此阶段'}
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={waiting}
              onClick={() => void advance('end')}
            >
              结束本次运行
            </Button>
          </div>
        </section>
      )}
      {running && (
        <>
          <div className="flex flex-wrap gap-2">
            <Button
              disabled={waiting || stopping}
              size="sm"
              onClick={() => void advance('continue')}
            >
              <Play />
              连续运行
            </Button>
            <Button
              disabled={waiting || stopping}
              size="sm"
              variant="outline"
              onClick={() => void advance('advance')}
            >
              <StepForward />
              执行一步
            </Button>
            <Button
              disabled={stopping}
              size="sm"
              variant="ghost"
              onClick={() => void advance('stop')}
            >
              <Square />
              停止运行
            </Button>
          </div>
          <details className="rounded-md border border-border px-3 py-2">
            <summary className="cursor-pointer text-sm font-medium">
              给某个 Bot 补充本次任务指示
            </summary>
            <form
              className="mt-3 space-y-2"
              onSubmit={(event) => {
                event.preventDefault()
                void sendNote()
              }}
            >
              <WorkflowSelect
                label="接收指示的 Bot"
                choices={workflow.participants.map((id) => ({ value: id, label: label(id) }))}
                value={target}
                onChange={setTarget}
              />
              <Textarea
                aria-label="任务指示"
                placeholder="这条指示只交给所选 Bot 的下一个步骤。"
                maxLength={4000}
                value={note}
                onChange={(e) => {
                  setNote(e.target.value)
                  setReceipt('')
                }}
                disabled={sending}
              />
              <Button size="sm" variant="outline" disabled={sending || !note.trim()}>
                {sending ? '正在排队…' : '添加指示'}
              </Button>
              {receipt && (
                <p role="status" className="text-xs text-muted-foreground">
                  {receipt}
                </p>
              )}
            </form>
          </details>
        </>
      )}
      {(error || pollError || (!retryable && run.error)) && (
        <p role="alert" className="break-words text-sm text-destructive">
          {error || pollError || run.error}
        </p>
      )}
      <WorkflowJournal run={run} label={label} onOpenBot={onOpenBot} />
    </div>
  )
}
