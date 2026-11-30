import { expect, it, vi } from 'vitest'
import type { AppState } from '@/store/types'
import { returnToTerminalView, type RailNavigationStore } from './app-rail-navigation'

it.each(['bots', 'bot-workflows'] as const)(
  'returns from the %s Bot Studio view without invoking a legacy page close action',
  (view) => {
    let activeView: AppState['activeView'] = view
    const closeLegacyPage = vi.fn()
    const setActiveView = vi.fn((next: AppState['activeView']) => {
      activeView = next
    })
    const store: RailNavigationStore = {
      getState: () => ({
        activeView,
        setActiveView,
        worktreeNavHistory: [],
        worktreeNavHistoryIndex: -1,
        closeTaskPage: closeLegacyPage,
        closeAutomationsPage: closeLegacyPage,
        closeArtifactsPage: closeLegacyPage,
        closeSkillsPage: closeLegacyPage,
        closeSettingsPage: closeLegacyPage,
        closeActivityPage: closeLegacyPage,
        closeSpacePage: closeLegacyPage,
        closeMobilePage: closeLegacyPage,
        closePluginsPage: closeLegacyPage
      }),
      setState: () => {}
    }

    returnToTerminalView(store)

    expect(activeView).toBe('terminal')
    expect(setActiveView).toHaveBeenCalledWith('terminal')
    expect(closeLegacyPage).not.toHaveBeenCalled()
  }
)
