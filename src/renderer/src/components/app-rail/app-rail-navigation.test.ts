import { expect, it, vi } from 'vitest'
import { returnToTerminalView, type RailNavigationStore } from './app-rail-navigation'

it.each(['bots', 'bot-workflows'] as const)(
  'returns from the %s Bot Studio view without invoking a legacy page close action',
  (view) => {
    let activeView: string = view
    const closeLegacyPage = vi.fn()
    const setActiveView = vi.fn((next: string) => {
      activeView = next
    })
    const store = {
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
      })
    } as unknown as RailNavigationStore

    returnToTerminalView(store)

    expect(activeView).toBe('terminal')
    expect(setActiveView).toHaveBeenCalledWith('terminal')
    expect(closeLegacyPage).not.toHaveBeenCalled()
  }
)
