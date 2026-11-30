import { MessagesSquare } from 'lucide-react'
import { useLayoutEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { WorkflowSelect } from './WorkflowSelect'
import { createNonSecureContextUuid } from '../../../../shared/identifiers/non-secure-context-uuid'
import { runBotStudioAction } from './bot-profiles'
import {
  memberLabel,
  type OpenWorkflowBot,
  type Workflow,
  type WorkflowMember,
  type WorkflowRun
} from './workflow-model'

type Props = {
  run: WorkflowRun
  workflow: Workflow
  bots: WorkflowMember[]
  onUpdate: (run: WorkflowRun) => void
  onOpenBot: OpenWorkflowBot
}

const clock = new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit' })

export function WorkflowDiscussion({ run, workflow, bots, onUpdate, onOpenBot }: Props) {
  const [message, setMessage] = useState('')
  const [recipient, setRecipient] = useState('group')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')
  const [away, setAway] = useState(false)
  const list = useRef<HTMLDivElement>(null)
  const follow = useRef(true)
  const sendingRef = useRef(false)
  const delivery = useRef<{ text: string; recipient: string; id: string } | null>(null)
  const label = (id: string) => {
    const bot = bots.find((b) => b.id === id)
    return bot ? memberLabel(bot, bots) : (workflow.nodes.find((n) => n.bot_id === id)?.label ?? id)
  }
  const events = run.events.filter((event) => event.kind !== 'direct')
  const bySeq = new Map(events.map((event) => [event.seq, event]))
  const last = events.at(-1)?.seq
  const pending = run.discussion_pending
  const current = workflow.stages[run.stage_index]?.bot_ids[run.turn_index]
  const asking = recipient !== 'group'
  const canSend = Boolean(message.trim()) && !sending && !(asking && pending)

  useLayoutEffect(() => {
    if (list.current && follow.current) {
      list.current.scrollTop = list.current.scrollHeight
    }
  }, [last, run.id])

  async function send() {
    if (!canSend || sendingRef.current) {
      return
    }
    const text = message.trim()
    const target = asking ? recipient : ''
    if (delivery.current?.text !== text || delivery.current.recipient !== target) {
      delivery.current = {
        text,
        recipient: target,
        id: createNonSecureContextUuid().replaceAll('-', '')
      }
    }
    const deliveryId = delivery.current.id
    await runBotStudioAction(
      () => {
        sendingRef.current = true
        setSending(true)
        setError('')
      },
      async () => {
        const data = (await window.api.botStudio.request(
          `/api/runs/${encodeURIComponent(run.id)}/messages`,
          {
            message_id: deliveryId,
            message: text,
            recipient: target
          }
        )) as { run: WorkflowRun }
        follow.current = true
        setAway(false)
        onUpdate(data.run)
        delivery.current = null
        setMessage('')
      },
      (error) => setError(String(error)),
      () => {
        sendingRef.current = false
        setSending(false)
      }
    )
  }

  return (
    <aside id="studio-flow-discussion" className="studio-discussion" aria-label="工作流群组对话">
      <header className="studio-discussion-head">
        <h2>
          <MessagesSquare aria-hidden />
          群组对话
        </h2>
        <span className="studio-meta">{workflow.participants.length} 位成员</span>
      </header>
      <div
        ref={list}
        className="studio-discussion-feed scrollbar-sleek"
        role="log"
        aria-label="本次运行的公开对话"
        aria-live="polite"
        aria-relevant="additions"
        tabIndex={0}
        onScroll={(event) => {
          const node = event.currentTarget
          follow.current = node.scrollHeight - node.scrollTop - node.clientHeight < 36
          setAway(!follow.current)
        }}
      >
        <article className="studio-speech" data-author="user">
          <header>
            <strong>你</strong>
            <span>发起任务</span>
          </header>
          <p>{run.task}</p>
        </article>
        {events.map((event) => {
          const user = event.kind === 'user'
          const system =
            event.kind === 'system' || event.kind === 'error' || event.kind === 'reply_error'
          const previous = bySeq.get(event.context_seq ?? 0)
          const sender = event.bot_id
          const time = event.at ? new Date(event.at) : null
          return (
            <article
              key={event.seq}
              className="studio-speech"
              data-author={system ? 'system' : user ? 'user' : 'agent'}
            >
              <header>
                {!system && sender ? (
                  <button
                    type="button"
                    className="studio-speaker"
                    title={`打开 ${label(sender)} 的会话`}
                    onClick={() => onOpenBot(sender, run.id)}
                  >
                    {label(sender)}
                  </button>
                ) : (
                  <strong>{user ? '你' : '工作流'}</strong>
                )}
                {event.recipient && <span>→ {label(event.recipient)}</span>}
                {previous && (
                  <span>
                    {previous.kind === 'user'
                      ? '接续你的发言'
                      : previous.bot_id && `接续 ${label(previous.bot_id)}`}
                  </span>
                )}
                {event.kind === 'reply' && <span>回应你的提问</span>}
                <span>
                  阶段 {event.stage + 1} · 第 {event.round} 轮
                </span>
                {time && Number.isFinite(time.getTime()) && (
                  <time dateTime={event.at} title={time.toLocaleString()}>
                    {clock.format(time)}
                  </time>
                )}
              </header>
              <p
                className={
                  event.kind === 'error' || event.kind === 'reply_error'
                    ? 'studio-record-error'
                    : undefined
                }
              >
                {event.text}
              </p>
            </article>
          )
        })}
      </div>
      {away && (
        <Button
          type="button"
          size="xs"
          variant="ghost"
          onClick={() => {
            follow.current = true
            if (list.current) {
              list.current.scrollTop = list.current.scrollHeight
            }
            setAway(false)
          }}
        >
          跳到最新消息
        </Button>
      )}
      <form
        className="studio-discussion-form"
        onSubmit={(e) => {
          e.preventDefault()
          void send()
        }}
      >
        <p className="studio-meta" role="status">
          {pending
            ? `正在等待 ${label(pending.bot_id)} 回复提问…`
            : run.busy && current
              ? `${label(current)} 正在执行本轮任务…`
              : run.status === 'running' && current
                ? `下一位发言 · ${label(current)}`
                : '可以点名成员，继续讨论这次运行。'}
        </p>
        <Textarea
          aria-label="群组发言"
          maxLength={4000}
          value={message}
          disabled={sending}
          placeholder="加入这次讨论…"
          onChange={(e) => {
            setMessage(e.target.value)
            setError('')
          }}
        />
        <div className="studio-discussion-actions">
          <WorkflowSelect
            label="群组发言对象"
            value={recipient}
            onChange={setRecipient}
            disabled={sending}
            choices={[
              { value: 'group', label: '发给全组' },
              ...workflow.participants.map((id) => ({ value: id, label: `请 ${label(id)} 回复` }))
            ]}
          />
          <Button type="submit" size="sm" disabled={!canSend}>
            {sending ? '发送中…' : '发送'}
          </Button>
        </div>
        <p className="studio-meta">
          {asking
            ? '提问和回复对本组可见。'
            : run.status === 'running'
              ? '已开始的步骤会继续执行，后续步骤可读取你的发言。'
              : '发言会保存在本次记录中。'}
        </p>
        {error && (
          <p role="alert" className="studio-inline-error">
            {error}
          </p>
        )}
      </form>
    </aside>
  )
}
