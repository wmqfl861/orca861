// @vitest-environment happy-dom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { WorkflowGraph } from './WorkflowGraph'
import type { Workflow, WorkflowRun } from './workflow-model'

afterEach(cleanup)

it('opens the selected participant and run even when same-provider bots share a name', () => {
  const onOpenBot = vi.fn()
  const bots = [
    { id: 'writer-1', name: 'Editor', provider: 'codex' },
    { id: 'review-2', name: 'Editor', provider: 'codex' }
  ]
  const flow: Workflow = {
    id: 'flow',
    title: 'Review',
    source: '',
    max_calls: 6,
    participants: ['writer-1', 'review-2'],
    stages: [
      {
        kind: 'loop',
        rounds: 3,
        instruction: 'Review the brief',
        stop_condition: 'accepted',
        bot_ids: ['writer-1', 'review-2']
      }
    ],
    nodes: [
      { id: 'n1', bot_id: 'writer-1', label: 'Editor', stage: 0 },
      { id: 'n2', bot_id: 'review-2', label: 'Editor', stage: 0 }
    ]
  }
  const run: WorkflowRun = {
    id: 'second-run',
    workflow_id: 'flow',
    task: 'Check',
    status: 'running',
    stage_index: 0,
    round_index: 0,
    turn_index: 0,
    events: []
  }
  const view = render(<WorkflowGraph workflow={flow} bots={bots} run={run} onOpenBot={onOpenBot} />)
  fireEvent.click(screen.getAllByRole('button')[1])
  expect(onOpenBot).toHaveBeenCalledWith('review-2', 'second-run')
  view.rerender(<WorkflowGraph workflow={flow} bots={bots} onOpenBot={onOpenBot} />)
  fireEvent.click(screen.getAllByRole('button')[0])
  expect(onOpenBot).toHaveBeenLastCalledWith('writer-1', undefined)
})
