import { useState, type FormEvent } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { WorkflowSelect } from './WorkflowSelect'
import { memberLabel, type Workflow, type WorkflowMember } from './workflow-model'
import { runBotStudioAction } from './bot-profiles'

type Stage = Workflow['stages'][number]
const kinds = { sequence: '顺序执行', discussion: '群组讨论', loop: '循环评审' }
const newStage = (): Stage => ({
  kind: 'sequence',
  bot_ids: [],
  rounds: 1,
  instruction: '',
  stop_condition: ''
})
const kindChoices = Object.entries(kinds).map(([value, label]) => ({ value, label }))

function moved<T>(items: T[], from: number, to: number) {
  const next = [...items]
  next.splice(to, 0, ...next.splice(from, 1))
  return next
}

function stageProblem(stage: Stage, bots: WorkflowMember[]) {
  if (!stage.instruction.trim()) {
    return '请填写阶段指令。'
  }
  if (!stage.bot_ids.length) {
    return '请添加执行成员。'
  }
  if (stage.bot_ids.some((id) => !bots.some((bot) => bot.id === id))) {
    return '请替换已不可用的成员。'
  }
  if (stage.kind !== 'sequence' && new Set(stage.bot_ids).size !== stage.bot_ids.length) {
    return '讨论或评审中，同一个成员只需添加一次。'
  }
  if (stage.kind === 'discussion' && stage.bot_ids.length < 2) {
    return '群组讨论需要至少两位不同成员。'
  }
  if (!Number.isInteger(stage.rounds) || stage.rounds < 1 || stage.rounds > 12) {
    return '请输入 1 到 12 的整数轮数。'
  }
  if (stage.kind === 'loop' && !stage.stop_condition.trim()) {
    return '请填写评审通过条件。'
  }
  return ''
}

export function WorkflowEditor({
  workflow,
  bots,
  onSave,
  onCancel
}: {
  workflow?: Workflow
  bots: WorkflowMember[]
  onSave: (workflow: Workflow) => void
  onCancel: () => void
}) {
  const [title, setTitle] = useState(workflow?.title || '')
  const [stages, setStages] = useState<Stage[]>(() => workflow?.stages || [newStage()])
  const [index, setIndex] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const stage = stages[index]
  const calls = stages.reduce((sum, item) => sum + item.bot_ids.length * item.rounds, 0)
  const name = (id: string) => {
    const bot = bots.find((b) => b.id === id)
    return bot ? memberLabel(bot, bots) : '成员不可用'
  }
  const choices = bots.filter((b) => stage.kind === 'sequence' || !stage.bot_ids.includes(b.id))
  function changeStages(next: Stage[], selected = index) {
    setStages(next)
    setIndex(selected)
    setError('')
  }
  function patch(change: Partial<Stage>) {
    changeStages(stages.map((s, i) => (i === index ? { ...s, ...change } : s)))
  }
  async function save(event: FormEvent) {
    event.preventDefault()
    if (busy) {
      return
    }
    if (!title.trim()) {
      setError('请填写工作流名称。')
      return
    }
    const invalid = stages.findIndex((s) => stageProblem(s, bots))
    if (invalid !== -1) {
      setIndex(invalid)
      setError(`阶段 ${invalid + 1} · ${stageProblem(stages[invalid], bots)}`)
      return
    }
    if (calls > 120) {
      setError('每个工作流最多调用 120 次，请减少轮数或成员。')
      return
    }
    await runBotStudioAction(
      () => {
        setBusy(true)
        setError('')
      },
      async () => {
        const path = workflow
          ? `/api/workflows/${encodeURIComponent(workflow.id)}/edit`
          : '/api/workflows'
        const response = (await window.api.botStudio.request(path, {
          title: title.trim(),
          stages,
          ...(workflow && { revision: workflow.revision ?? 1 })
        })) as { workflow: Workflow }
        onSave(response.workflow)
      },
      (error) => setError(error instanceof Error ? error.message : String(error)),
      () => setBusy(false)
    )
  }

  return (
    <form
      className="studio-plan-editor studio-canvas-panel"
      onSubmit={save}
      onKeyDown={(e) => {
        if (e.key === 'Escape' && !e.defaultPrevented && !busy && !e.nativeEvent.isComposing) {
          onCancel()
        }
      }}
    >
      <header className="studio-plan-heading">
        <div>
          <h2>{workflow ? '编辑工作流' : '手动编排'}</h2>
          <p className="studio-meta">
            {stages.length} 个阶段 · 最多调用 {calls} 次
          </p>
        </div>
        <div className="studio-editor-actions">
          <Button type="button" variant="ghost" size="sm" onClick={onCancel} disabled={busy}>
            取消
          </Button>
          <Button type="submit" size="sm" disabled={busy}>
            {busy ? '保存中…' : '保存工作流'}
          </Button>
        </div>
      </header>
      <fieldset disabled={busy} className="studio-editor-fields">
        <div className="studio-editor-title">
          <Label htmlFor="studio-plan-name">工作流名称</Label>
          <Input
            id="studio-plan-name"
            autoFocus
            required
            maxLength={160}
            value={title}
            onChange={(e) => {
              setTitle(e.target.value)
              setError('')
            }}
            placeholder="例如，周报编写与复核"
          />
        </div>
        <div className="studio-editor-columns">
          <nav className="studio-stage-picker" aria-label="选择编辑阶段">
            <h3>阶段顺序</h3>
            <ol>
              {stages.map((s, i) => (
                <li key={i}>
                  <button
                    type="button"
                    className="studio-stage-choice"
                    aria-current={i === index ? 'step' : undefined}
                    onClick={() => setIndex(i)}
                  >
                    <span className="studio-step-number">{i + 1}</span>
                    <span>
                      <strong>{kinds[s.kind]}</strong>
                      <small>{s.instruction.trim() || '待填写指令'}</small>
                    </span>
                  </button>
                </li>
              ))}
            </ol>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={stages.length >= 20}
              onClick={() => changeStages([...stages, newStage()], stages.length)}
            >
              添加阶段
            </Button>
          </nav>
          <section className="studio-stage-fields" aria-label={`编辑阶段 ${index + 1}`}>
            <header className="studio-stage-tools">
              <h3>阶段 {index + 1}</h3>
              <div>
                <Button
                  type="button"
                  size="xs"
                  variant="ghost"
                  disabled={index === 0}
                  onClick={() => changeStages(moved(stages, index, index - 1), index - 1)}
                >
                  上移阶段
                </Button>
                <Button
                  type="button"
                  size="xs"
                  variant="ghost"
                  disabled={index === stages.length - 1}
                  onClick={() => changeStages(moved(stages, index, index + 1), index + 1)}
                >
                  下移阶段
                </Button>
                <Button
                  type="button"
                  size="xs"
                  variant="ghost"
                  disabled={stages.length === 1}
                  onClick={() =>
                    changeStages(
                      stages.filter((_, i) => i !== index),
                      Math.min(index, stages.length - 2)
                    )
                  }
                >
                  移除阶段
                </Button>
              </div>
            </header>
            <div className="studio-stage-options">
              <div>
                <span className="studio-field-label">执行方式</span>
                <WorkflowSelect
                  label="阶段执行方式"
                  value={stage.kind}
                  choices={kindChoices}
                  onChange={(value) => {
                    const kind = value as Stage['kind']
                    patch({
                      kind,
                      rounds:
                        kind === 'sequence'
                          ? 1
                          : stage.kind === 'sequence'
                            ? kind === 'loop'
                              ? 3
                              : 2
                            : stage.rounds,
                      stop_condition: kind === 'loop' ? stage.stop_condition || '审核通过' : '',
                      stop_token: kind === 'loop' ? stage.stop_token || '[[PASS]]' : undefined
                    })
                  }}
                />
              </div>
              {stage.kind !== 'sequence' && (
                <div>
                  <Label htmlFor="studio-stage-rounds">
                    {stage.kind === 'loop' ? '最多轮数' : '讨论轮数'}
                  </Label>
                  <Input
                    id="studio-stage-rounds"
                    type="number"
                    min={1}
                    max={12}
                    value={stage.rounds || ''}
                    onChange={(e) => patch({ rounds: Number(e.target.value) })}
                  />
                </div>
              )}
            </div>
            <div>
              <Label htmlFor="studio-stage-instruction">阶段指令</Label>
              <Textarea
                id="studio-stage-instruction"
                maxLength={4000}
                value={stage.instruction}
                placeholder="希望这些成员完成什么、交付什么？"
                onChange={(e) => patch({ instruction: e.target.value })}
              />
            </div>
            <div className="studio-members-heading">
              <h3>成员执行顺序</h3>
              <WorkflowSelect
                label="添加执行成员"
                value="add"
                disabled={!choices.length || stage.bot_ids.length >= 12}
                choices={[
                  { value: 'add', label: '添加成员…' },
                  ...choices.map((b) => ({ value: b.id, label: name(b.id) }))
                ]}
                onChange={(id) => {
                  if (id !== 'add') {
                    patch({ bot_ids: [...stage.bot_ids, id] })
                  }
                }}
              />
            </div>
            <ol className="studio-ordered-members">
              {stage.bot_ids.map((id, i) => (
                <li key={`${id}-${i}`}>
                  <span className="studio-member-number">{i + 1}</span>
                  <span className="studio-order-name">{name(id)}</span>
                  <Button
                    type="button"
                    size="xs"
                    variant="ghost"
                    aria-label={`上移成员 ${i + 1} ${name(id)}`}
                    disabled={i === 0}
                    onClick={() => patch({ bot_ids: moved(stage.bot_ids, i, i - 1) })}
                  >
                    上移
                  </Button>
                  <Button
                    type="button"
                    size="xs"
                    variant="ghost"
                    aria-label={`下移成员 ${i + 1} ${name(id)}`}
                    disabled={i + 1 === stage.bot_ids.length}
                    onClick={() => patch({ bot_ids: moved(stage.bot_ids, i, i + 1) })}
                  >
                    下移
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="xs"
                    aria-label={`移除成员 ${i + 1} ${name(id)}`}
                    onClick={() => patch({ bot_ids: stage.bot_ids.filter((_, n) => n !== i) })}
                  >
                    移除
                  </Button>
                </li>
              ))}
            </ol>
            {stage.kind === 'loop' && (
              <div>
                <Label htmlFor="studio-stage-condition">评审通过条件</Label>
                <Input
                  id="studio-stage-condition"
                  maxLength={1000}
                  value={stage.stop_condition}
                  onChange={(e) => patch({ stop_condition: e.target.value })}
                />
                <p className="studio-meta">每轮由最后一位成员评审，达到上限后由你决定是否通过。</p>
              </div>
            )}
          </section>
        </div>
      </fieldset>
      {error && (
        <p className="studio-editor-error" role="alert">
          {error}
        </p>
      )}
    </form>
  )
}
