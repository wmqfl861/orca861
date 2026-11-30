import { GitBranch, MessagesSquare, Plus, Repeat2, Route } from 'lucide-react'
import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { WorkflowSelect } from './WorkflowSelect'
import { runBotStudioAction } from './bot-profiles'
import { memberLabel, type Workflow, type WorkflowMember, type WorkflowRun } from './workflow-model'

export function WorkflowDraft({
  bots,
  onOpenBots,
  onManual,
  onSave
}: {
  bots: WorkflowMember[]
  onOpenBots?: () => void
  onManual: () => void
  onSave: (workflow: Workflow) => void
}) {
  const [text, setText] = useState('')
  const [planner, setPlanner] = useState('local')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const mention = (b: WorkflowMember) =>
    `@${
      bots.filter((other) => other.name.toLowerCase() === b.name.toLowerCase()).length > 1
        ? b.id
        : b.name
    }`
  const a = bots[0] && mention(bots[0])
  const b = bots[1] && mention(bots[1])
  const presets = [
    {
      label: '顺序交接',
      Icon: Route,
      text: b ? `先让 ${a} 起草方案，然后由 ${b} 核对并交付` : `让 ${a} 整理任务并交付结果`
    },
    {
      label: '两轮讨论',
      Icon: MessagesSquare,
      text: b ? `让 ${a} 和 ${b} 讨论两轮，然后由 ${a} 整理结论` : ''
    },
    {
      label: '循环评审',
      Icon: Repeat2,
      text: `让 ${a}${b ? ` 和 ${b}` : ''} 迭代方案，最多三轮，直到审核通过`
    }
  ]
  const example = (b ? presets[1] : presets[0]).text
  async function save() {
    await runBotStudioAction(
      () => {
        setBusy(true)
        setError('')
      },
      async () => {
        const data = (await window.api.botStudio.request('/api/workflows', {
          text: text.trim(),
          planner_id: planner === 'local' ? '' : planner
        })) as { workflow: Workflow }
        onSave(data.workflow)
      },
      (error) => setError(String(error)),
      () => setBusy(false)
    )
  }

  return (
    <section className="studio-draft">
      <div className="studio-draft-heading">
        <h2>编排工作流</h2>
        {bots.length > 0 && (
          <Button type="button" size="sm" variant="outline" onClick={onManual} disabled={busy}>
            手动编排
          </Button>
        )}
      </div>
      {!bots.length ? (
        <div className="space-y-3">
          <p className="text-sm text-muted-foreground">
            先创建一个 Bot，再把它加入工作流。群组讨论需要至少两个 Bot。
          </p>
          {onOpenBots && (
            <Button onClick={onOpenBots} size="sm">
              <Plus />
              创建 Bot
            </Button>
          )}
        </div>
      ) : (
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault()
            void save()
          }}
        >
          <div className="studio-templates" aria-label="工作流模板">
            {presets.map(({ label, Icon, text: preset }) => (
              <Button
                key={label}
                variant="outline"
                size="sm"
                type="button"
                disabled={busy || !preset}
                title={preset || '两轮讨论至少需要两个 Bot'}
                onClick={() => setText(preset)}
              >
                <Icon />
                {label}
              </Button>
            ))}
          </div>
          <Label htmlFor="bot-workflow-description">任务描述</Label>
          <Textarea
            id="bot-workflow-description"
            disabled={busy}
            maxLength={4000}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={example}
            className="min-h-24"
          />
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-xs text-muted-foreground">插入成员</span>
            {bots.map((bot) => (
              <Button
                type="button"
                key={bot.id}
                size="xs"
                variant="secondary"
                disabled={busy}
                onClick={() => setText((value) => `${value} ${mention(bot)} `)}
              >
                {memberLabel(bot, bots)}
              </Button>
            ))}
          </div>
          <div className="studio-draft-actions">
            <WorkflowSelect
              label="编排方式"
              value={planner}
              onChange={setPlanner}
              choices={[
                { value: 'local', label: '本地规则编排' },
                ...bots.map((bot) => ({
                  value: bot.id,
                  label: `由 ${memberLabel(bot, bots)} 编排`
                }))
              ]}
            />
            <Button size="sm" disabled={busy || !text.trim()}>
              <GitBranch />
              {busy ? '正在生成…' : '生成工作流'}
            </Button>
          </div>
          {error && (
            <p role="alert" className="break-words text-sm text-destructive">
              {error}
            </p>
          )}
        </form>
      )}
    </section>
  )
}

export function NewRun({
  workflow,
  onStart
}: {
  workflow: Workflow
  onStart: (r: WorkflowRun) => void
}) {
  const [task, setTask] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function start() {
    await runBotStudioAction(
      () => {
        setBusy(true)
        setError('')
      },
      async () => {
        const data = (await window.api.botStudio.request(
          `/api/workflows/${encodeURIComponent(workflow.id)}/runs`,
          { task: task.trim() }
        )) as { run: WorkflowRun }
        onStart(data.run)
      },
      (error) => setError(String(error)),
      () => setBusy(false)
    )
  }
  return (
    <form
      className="space-y-2"
      onSubmit={(e) => {
        e.preventDefault()
        void start()
      }}
    >
      <Label htmlFor="bot-workflow-task">这次运行要完成什么？</Label>
      <Textarea
        id="bot-workflow-task"
        maxLength={24000}
        value={task}
        placeholder="例如，整理本周用户访谈，输出一份可交付的摘要"
        disabled={busy}
        onChange={(e) => setTask(e.target.value)}
      />
      <Button disabled={busy || !task.trim()} size="sm">
        {busy ? '正在创建…' : '创建运行'}
      </Button>
      {error && (
        <p role="alert" className="break-words text-sm text-destructive">
          {error}
        </p>
      )}
    </form>
  )
}
