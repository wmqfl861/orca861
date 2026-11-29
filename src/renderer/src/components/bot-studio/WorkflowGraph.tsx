import { ArrowDown, ArrowRight, Check, MessageSquare, MessagesSquare, Repeat2, Route } from 'lucide-react'
import { Fragment } from 'react'
import { Button } from '@/components/ui/button'
import { agentNames, memberLabel, type OpenWorkflowBot, type Workflow, type WorkflowMember, type WorkflowRun } from './workflow-model'

const stages = {
  sequence: { label: '顺序执行', icon: Route },
  discussion: { label: '群组讨论', icon: MessagesSquare },
  loop: { label: '循环评审', icon: Repeat2 }
}

export function WorkflowGraph({ workflow, bots, run, onOpenBot }: {
  workflow: Workflow
  bots: WorkflowMember[]
  run?: WorkflowRun
  onOpenBot: OpenWorkflowBot
}) {
  return (
    <ol className="studio-graph" aria-label="工作流阶段">
      {workflow.stages.map((stage, index) => {
        const { label, icon: Icon } = stages[stage.kind]
        const current = run?.status === 'running' && run.stage_index === index
        const held = run?.stage_index === index && (run.status === 'needs_review' || run.status === 'failed' || run.status === 'interrupted')
        const finished = run && (run.status === 'completed' || index < run.stage_index)
        const nodes = workflow.nodes.filter((node) => node.stage === index)
        return (
          <li key={index} className="studio-stage" data-current={current || held}>
            {index > 0 && <div className="studio-stage-link" aria-hidden><ArrowDown /></div>}
            <section className="studio-stage-card" aria-label={`阶段 ${index + 1} · ${label}`}>
              <header className="studio-stage-head"><Icon aria-hidden />
                <h3>阶段 {index + 1} · {label}</h3>
                {stage.kind !== 'sequence' && <span className="studio-tag">{stage.kind === 'loop' ? '最多 ' : ''}{stage.rounds} 轮</span>}
                {current && <span className="studio-stage-status" aria-current="step">当前 · 第 {run.round_index + 1} 轮</span>}
                {held && <span className="studio-stage-status" aria-current="step">{run.status === 'needs_review' ? '待人工复核' : run.status === 'failed' ? '本步失败' : '本步中断'}</span>}
                {finished && <span className="studio-stage-status"><Check size={13} />已完成</span>}
              </header>
              <p className="studio-stage-instruction">{stage.instruction}</p>
              <div className="studio-node-lane">
                {nodes.map((node, turn) => {
                  const bot = bots.find((b) => b.id === node.bot_id)
                  const name = bot ? memberLabel(bot, bots) : node.label
                  const active = current && run.turn_index === turn
                  return (
                    <Fragment key={node.id}>
                      {turn > 0 && <ArrowRight className="studio-node-link" aria-hidden />}
                      <Button variant={active ? 'secondary' : 'outline'} size="sm" type="button" className="studio-node"
                        aria-label={`与 ${name} 对话`} aria-current={active ? 'step' : undefined} disabled={!bot}
                        title={`打开 ${name} 的对话`} onClick={() => onOpenBot(node.bot_id, run?.id)}>
                        <MessageSquare aria-hidden /><span><strong>{name}</strong><small>{bot ? agentNames[bot.provider] || bot.provider : 'Bot 不可用'}</small></span>
                      </Button>
                    </Fragment>
                  )
                })}
              </div>
              {stage.kind === 'loop' && <div className="studio-return"><Repeat2 aria-hidden />
                <span>通过「{stage.stop_condition}」后继续，达到上限时交由人工复核。</span></div>}
              {stage.kind === 'discussion' && stage.rounds > 1 && <div className="studio-return"><Repeat2 aria-hidden />
                <span>返回首位成员，按相同顺序进入下一轮。</span></div>}
            </section>
          </li>
        )
      })}
    </ol>
  )
}
