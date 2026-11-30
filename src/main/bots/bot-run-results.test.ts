import { describe, expect, it } from 'vitest'
import type { AutomationRun } from '../../shared/automations/history/automation-run'
import { normalizeLoadedAutomationRuns } from '../persistence/loading-store/profile-loading/normalize-loaded-state-collections'
import { botRunCompletionForUnavailable } from './bot-run-results'

const NOTICE =
  "This run's message was answered together with another message, so its result wasn't posted."

describe('a run answered together with another message', () => {
  it('completes without attempting another result delivery', () => {
    const completion = botRunCompletionForUnavailable('shared')
    expect(completion).toEqual({ status: 'completed', outputSnapshot: null, error: NOTICE })
  })

  it('reads as completed when an older build stored it as failed', () => {
    const run: AutomationRun = {
      id: 'r1',
      automationId: 'a1',
      title: 'Daily bot',
      scheduledFor: 1,
      status: 'dispatch_failed',
      trigger: 'manual',
      workspaceId: null,
      sessionKind: 'terminal',
      chatSessionId: null,
      terminalSessionId: null,
      terminalPaneKey: null,
      terminalPtyId: null,
      outputSnapshot: null,
      precheckResult: null,
      usage: null,
      error: NOTICE,
      startedAt: null,
      dispatchedAt: null,
      createdAt: 1,
      runNumber: 25
    }
    const other: AutomationRun = {
      ...run,
      id: 'r2',
      runNumber: 26,
      error: 'Could not start.'
    }
    let saved = false
    const runs = normalizeLoadedAutomationRuns(
      { automationRuns: [run, other] },
      () => (saved = true)
    )
    expect(runs.map((entry) => entry.status)).toEqual(['completed', 'dispatch_failed'])
    expect(saved).toBe(true)
  })
})
