import { Plus, Workflow as WorkflowIcon } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { WorkflowGraph } from './WorkflowGraph'
import { WorkflowDiscussion } from './WorkflowDiscussion'
import { WorkflowEditor } from './WorkflowEditor'
import { WorkflowRunPanel, runLabels } from './WorkflowRunPanel'
import { WorkflowSelect } from './WorkflowSelect'
import { WorkflowDraft, NewRun } from './WorkflowDraft'
import {
  type OpenWorkflowBot,
  type Workflow,
  type WorkflowMember,
  type WorkflowRun,
  type WorkflowState
} from './workflow-model'

const draftId = 'new'

export function WorkflowTab({
  onOpenBot,
  onOpenBots,
  active = true
}: {
  onOpenBot: OpenWorkflowBot
  onOpenBots?: () => void
  active?: boolean
}) {
  const [state, setState] = useState<WorkflowState | null>(null)
  const [selected, setSelected] = useState('')
  const [runId, setRunId] = useState('')
  const [loadError, setLoadError] = useState('')
  const [reload, setReload] = useState(0)
  const [editing, setEditing] = useState(false)
  const [compactPane, setCompactPane] = useState<'plan' | 'run' | 'discussion'>('plan')
  const [detailError, setDetailError] = useState('')
  const [retryDetail, setRetryDetail] = useState(0)

  useEffect(() => {
    if (!active) {
      return
    }
    let current = true
    void window.api.botStudio
      .request('/api/overview')
      .then((response) => {
        if (current) {
          const fresh = response as WorkflowState
          setState((old) => {
            if (!old) {
              return fresh
            }
            const cached = new Map(old.runs.map((r) => [r.id, r]))
            return {
              ...fresh,
              runs: fresh.runs.map((r) => {
                const previous = cached.get(r.id)
                return previous &&
                  'events' in previous &&
                  'event_seq' in r &&
                  (previous.event_seq ?? previous.events.length) === r.event_seq &&
                  previous.status === r.status
                  ? { ...previous, busy: r.busy, automatic: r.automatic }
                  : r
              })
            }
          })
          setLoadError('')
        }
      })
      .catch((e: unknown) => {
        if (current) {
          setLoadError(String(e))
        }
      })
    return () => {
      current = false
    }
  }, [active, reload])

  const updateRun = useCallback((run: WorkflowRun) => {
    setState((prev) => {
      if (!prev) {
        return prev
      }
      const saved = prev.runs.find((r) => r.id === run.id)
      if (
        saved &&
        'events' in saved &&
        ((saved.event_seq ?? saved.events.length) > (run.event_seq ?? run.events.length) ||
          ((saved.event_seq ?? saved.events.length) === (run.event_seq ?? run.events.length) &&
            saved.status !== 'running' &&
            run.status === 'running'))
      ) {
        return prev
      }
      return {
        ...prev,
        runs: saved ? prev.runs.map((r) => (r.id === run.id ? run : r)) : [run, ...prev.runs]
      }
    })
  }, [])

  const workflow = state?.workflows.find((w) => w.id === (selected || state.workflows[0]?.id))
  const runs = state?.runs.filter((r) => r.workflow_id === workflow?.id) || []
  const picked = runs.find((r) => r.id === (runId || runs[0]?.id))
  const run = picked && 'events' in picked ? picked : undefined
  const detailId = picked && !run ? picked.id : ''
  useEffect(() => {
    if (!active || !detailId) {
      return
    }
    let current = true
    setDetailError('')
    void window.api.botStudio.request(`/api/runs/${encodeURIComponent(detailId)}`).then(
      (data) => {
        if (current) {
          updateRun((data as { run: WorkflowRun }).run)
        }
      },
      (error: unknown) => {
        if (current) {
          setDetailError(String(error))
        }
      }
    )
    return () => {
      current = false
    }
  }, [active, detailId, retryDetail, updateRun])
  const displayed =
    workflow && run?.plan
      ? { ...run.plan, id: workflow.id, revision: run.plan_revision ?? 1 }
      : workflow
  const historical = Boolean(
    run && displayed && (displayed.revision ?? 1) !== (workflow?.revision ?? 1)
  )
  function savedWorkflow(w: Workflow) {
    setState((s) => s && { ...s, workflows: [w, ...s.workflows.filter((old) => old.id !== w.id)] })
    setSelected(w.id)
    setRunId(draftId)
    setEditing(false)
    setCompactPane('plan')
  }
  return (
    <div className="studio-flow-page">
      <header className="studio-titlebar">
        <WorkflowIcon aria-hidden className="size-5" />
        <h1>工作流</h1>
        <div className="studio-toolbar-spacer" />
        {!!state?.workflows.length && !editing && (
          <>
            <WorkflowSelect
              label="已保存的工作流"
              value={workflow?.id || draftId}
              choices={[
                { value: draftId, label: '新工作流' },
                ...state.workflows.map((w) => ({ value: w.id, label: w.title }))
              ]}
              onChange={(id) => {
                setSelected(id)
                setRunId('')
                setCompactPane('plan')
              }}
            />
            {workflow && (
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  setSelected(draftId)
                  setRunId('')
                }}
              >
                <Plus />
                新建工作流
              </Button>
            )}
          </>
        )}
      </header>
      {workflow && !editing && (
        <nav className="studio-flow-switch" aria-label="工作流面板">
          <Button
            type="button"
            size="sm"
            variant={compactPane === 'plan' ? 'secondary' : 'ghost'}
            aria-pressed={compactPane === 'plan'}
            aria-controls="studio-flow-canvas"
            onClick={() => setCompactPane('plan')}
          >
            流程图
          </Button>
          <Button
            type="button"
            size="sm"
            variant={compactPane === 'run' ? 'secondary' : 'ghost'}
            aria-pressed={compactPane === 'run'}
            aria-controls="studio-flow-inspector"
            onClick={() => setCompactPane('run')}
          >
            运行面板
          </Button>
          {picked && (
            <Button
              type="button"
              size="sm"
              variant={compactPane === 'discussion' ? 'secondary' : 'ghost'}
              aria-pressed={compactPane === 'discussion'}
              aria-controls="studio-flow-discussion"
              onClick={() => setCompactPane('discussion')}
            >
              群组对话
            </Button>
          )}
        </nav>
      )}
      <main className="studio-flow-scroll scrollbar-sleek">
        <div className="studio-flow-body">
          {loadError && (
            <div
              role="alert"
              className="flex flex-wrap items-center gap-2 text-sm text-destructive"
            >
              {loadError}
              <Button size="xs" variant="outline" onClick={() => setReload((r) => r + 1)}>
                重试
              </Button>
            </div>
          )}
          {!state && !loadError && (
            <p role="status" className="text-sm text-muted-foreground">
              正在读取工作流…
            </p>
          )}
          {state &&
            (editing ? (
              <WorkflowEditor
                key={workflow?.id || draftId}
                workflow={workflow}
                bots={state.bots}
                onSave={savedWorkflow}
                onCancel={() => {
                  setEditing(false)
                  setReload((n) => n + 1)
                }}
              />
            ) : !workflow || !displayed ? (
              <WorkflowDraft
                bots={state.bots}
                onOpenBots={onOpenBots}
                onManual={() => setEditing(true)}
                onSave={savedWorkflow}
              />
            ) : (
              <div
                className="studio-flow-grid"
                data-pane={compactPane}
                data-discussion={Boolean(run)}
              >
                <section
                  id="studio-flow-canvas"
                  className="studio-canvas-panel"
                  aria-label="工作流图"
                >
                  {detailId ? (
                    <div className="studio-canvas-head">
                      <h2>本次运行的流程</h2>
                    </div>
                  ) : (
                    <div className="studio-canvas-head">
                      <div className="studio-plan-heading-inline">
                        <h2>{displayed.title}</h2>
                        <Button
                          size="sm"
                          type="button"
                          variant="outline"
                          onClick={() => setEditing(true)}
                        >
                          {historical ? '编辑最新流程' : '编辑流程'}
                        </Button>
                      </div>
                      <p className="studio-meta">
                        {displayed.stages.length} 个阶段 · {displayed.participants.length} 个 Bot ·
                        最多调用 {displayed.max_calls} 次
                      </p>
                      {historical && (
                        <p className="studio-history-note">
                          本次运行使用版本 {displayed.revision}，当前流程为版本 {workflow.revision}
                          。
                        </p>
                      )}
                    </div>
                  )}
                  {!detailId && (
                    <WorkflowGraph
                      workflow={displayed}
                      bots={state.bots}
                      run={run}
                      onOpenBot={onOpenBot}
                    />
                  )}
                  {!detailId && displayed.source && (
                    <details className="studio-original">
                      <summary>原始编排描述</summary>
                      <p>{displayed.source}</p>
                    </details>
                  )}
                </section>
                <section id="studio-flow-inspector" className="studio-inspector">
                  <div className="flex flex-wrap items-center gap-3">
                    <h2 className="mr-auto">运行</h2>
                    {picked && (
                      <Button
                        type="button"
                        variant="outline"
                        size="xs"
                        onClick={() => setRunId(draftId)}
                      >
                        新建运行
                      </Button>
                    )}
                    {!!runs.length && (
                      <WorkflowSelect
                        label="选择运行"
                        value={picked?.id || draftId}
                        choices={[
                          { value: draftId, label: '新运行' },
                          ...runs.map((r) => ({
                            value: r.id,
                            label: `${
                              r.status === 'running' && (r.automatic || r.busy)
                                ? '执行中'
                                : runLabels[r.status]
                            } · ${r.task.slice(0, 48)} · ${r.id.slice(0, 6)}`
                          }))
                        ]}
                        onChange={setRunId}
                      />
                    )}
                  </div>
                  {detailId ? (
                    detailError ? (
                      <div role="alert" className="studio-decision">
                        <p>{detailError}</p>
                        <Button
                          type="button"
                          size="xs"
                          variant="outline"
                          onClick={() => setRetryDetail((n) => n + 1)}
                        >
                          重试读取
                        </Button>
                      </div>
                    ) : (
                      <p role="status" className="studio-meta">
                        正在读取本次运行…
                      </p>
                    )
                  ) : run ? (
                    <WorkflowRunPanel
                      key={run.id}
                      active={active}
                      run={run}
                      workflow={displayed}
                      bots={state.bots}
                      onUpdate={updateRun}
                      onOpenBot={onOpenBot}
                    />
                  ) : (
                    <NewRun
                      key={workflow.id}
                      workflow={workflow}
                      onStart={(r) => {
                        updateRun(r)
                        setRunId(r.id)
                        setCompactPane('run')
                      }}
                    />
                  )}
                </section>
                {run && (
                  <WorkflowDiscussion
                    key={run.id}
                    run={run}
                    workflow={displayed}
                    bots={state.bots}
                    onUpdate={updateRun}
                    onOpenBot={onOpenBot}
                  />
                )}
              </div>
            ))}
        </div>
      </main>
    </div>
  )
}
