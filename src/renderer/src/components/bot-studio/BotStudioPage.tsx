import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, FolderOpen, MessageSquare, Plus, Settings2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { useAppStore } from '@/store/index'
import { LOCAL_EXECUTION_HOST_ID } from '../../../../shared/execution-host/execution-host'
import { BotConversation } from './BotConversation'
import { BotIdentity } from './BotIdentity'
import { BotProfileEditor } from './BotProfileEditor'
import { BotsTab } from './BotsTab'
import { WorkflowTab } from './WorkflowTab'
import {
  botRequest,
  errorText,
  providerNames,
  type BotInventory,
  type BotProfile
} from './bot-profiles'
import './bot-studio.css'

type StudioView = 'bots' | 'bot-workflows'
type MemberView = { id: string; mode: 'profile' | 'chat'; runId?: string }

function MemberPane({
  bot,
  mode,
  context,
  visible,
  onMode,
  onBack,
  children
}: {
  bot: BotProfile
  mode: MemberView['mode']
  context?: string
  visible: boolean
  onMode: (mode: MemberView['mode']) => void
  onBack?: () => void
  children: React.ReactNode
}) {
  const [folderError, setFolderError] = useState('')
  async function openFolder() {
    setFolderError('')
    try {
      if (!(await window.api.shell.openFilePath(bot.workspace, LOCAL_EXECUTION_HOST_ID))) {
        setFolderError('无法打开工作区，请核对目录是否存在。')
      }
    } catch (error) {
      setFolderError(errorText(error))
    }
  }
  return (
    <section className="studio-member" aria-label={bot.name}>
      <header className="studio-member-head">
        {onBack && (
          <Button size="sm" variant="ghost" onClick={onBack}>
            <ArrowLeft />
            返回工作流
          </Button>
        )}
        <div className="studio-member-summary">
          <BotIdentity provider={bot.provider} />
          <div className="studio-member-name">
            <h1 title={bot.name}>{bot.name}</h1>
            <p>
              {providerNames[bot.provider]}
              {bot.role ? ` · ${bot.role}` : ''}
            </p>
          </div>
        </div>
        {bot.workspace && (
          <Button
            className="studio-folder"
            size="sm"
            variant="outline"
            title={bot.workspace}
            onClick={() => void openFolder()}
          >
            <FolderOpen />
            工作区
          </Button>
        )}
      </header>
      {context && <div className="studio-context">来自工作流 · {context}</div>}
      {folderError && (
        <p className="studio-inline-error" role="alert">
          {folderError}
        </p>
      )}
      <nav className="studio-member-nav" aria-label="Bot 视图">
        <button type="button" aria-pressed={mode === 'chat'} onClick={() => onMode('chat')}>
          <MessageSquare />
          对话
        </button>
        <button type="button" aria-pressed={mode === 'profile'} onClick={() => onMode('profile')}>
          <Settings2 />
          配置与资源
        </button>
      </nav>
      {mode === 'profile' ? children : visible && <BotConversation key={bot.id} bot={bot} />}
    </section>
  )
}

export default function BotStudioPage({ view }: { view: StudioView | null }) {
  const [inventory, setInventory] = useState<BotInventory | null>(null)
  const [member, setMember] = useState<MemberView | null>(null)
  const [workflowMember, setWorkflowMember] = useState<MemberView | null>(null)
  const [workflowMounted, setWorkflowMounted] = useState(view === 'bot-workflows')
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const workflowTrigger = useRef<HTMLElement | null>(null)
  useEffect(() => {
    if (view === 'bot-workflows') {
      setWorkflowMounted(true)
    }
    if (!view || !window.api.botStudio) {
      return
    }
    let current = true
    setError('')
    void botRequest<BotInventory>('/api/overview').then(
      (state) => {
        if (current) {
          setInventory(state)
        }
      },
      (e) => {
        if (current) {
          setError(errorText(e))
        }
      }
    )
    return () => {
      current = false
    }
  }, [view, refresh])

  function saveBot(bot: BotProfile) {
    setInventory((state) => {
      if (!state) {
        return state
      }
      const bots = [...state.bots.filter((b) => b.id !== bot.id), bot]
      bots.sort((a, b) => a.name.localeCompare(b.name) || a.id.localeCompare(b.id))
      return { ...state, bots }
    })
  }
  function openNewBot() {
    setMember(null)
    const store = useAppStore.getState()
    store.recordViewVisit('bots')
    store.setActiveView('bots')
  }
  function returnToFlow() {
    setWorkflowMember(null)
    requestAnimationFrame(() => workflowTrigger.current?.focus())
  }
  function pane(selection: MemberView, origin: StudioView) {
    const bot = inventory?.bots.find((b) => b.id === selection.id)
    const fromFlow = origin === 'bot-workflows'
    if (!bot || !inventory) {
      return (
        <div className="studio-empty" role="status">
          {inventory ? '当前列表中找不到这个 Bot。' : '正在读取 Bot…'}
          <Button
            variant="ghost"
            size="sm"
            onClick={fromFlow ? returnToFlow : () => setMember(null)}
          >
            {fromFlow ? '返回工作流' : '返回创建 Bot'}
          </Button>
        </div>
      )
    }
    const setSelection = fromFlow ? setWorkflowMember : setMember
    const run = fromFlow ? inventory.runs.find((r) => r.id === selection.runId) : undefined
    return (
      <MemberPane
        key={bot.id}
        bot={bot}
        mode={selection.mode}
        visible={view === origin}
        context={run ? `${run.plan.title} · ${run.task}` : undefined}
        onMode={(mode) => setSelection({ ...selection, mode })}
        onBack={fromFlow ? returnToFlow : undefined}
      >
        <BotProfileEditor bot={bot} inventory={inventory} onSaved={saveBot} />
      </MemberPane>
    )
  }
  return (
    <div className="studio-root" hidden={!view}>
      {error && (
        <div className="studio-inline-error" role="alert">
          {error}
          <Button size="sm" variant="outline" onClick={() => setRefresh((n) => n + 1)}>
            重试
          </Button>
        </div>
      )}
      {!window.api.botStudio && (
        <p className="studio-empty" role="status">
          请在 Orca 桌面版中打开 Bot 和工作流。
        </p>
      )}
      {view === 'bots' && !inventory && !error && window.api.botStudio && (
        <p className="studio-empty" role="status">
          正在读取 Bot 配置…
        </p>
      )}
      {inventory && (
        <div className="studio-screen" hidden={view !== 'bots'}>
          <BotsTab
            inventory={inventory}
            selectedId={member?.id}
            onNew={() => setMember(null)}
            onOpen={(id, mode) => setMember({ id, mode })}
          >
            {member ? (
              pane(member, 'bots')
            ) : (
              <>
                <header className="studio-titlebar">
                  <Plus aria-hidden />
                  <h1>创建 Bot</h1>
                </header>
                <BotProfileEditor
                  inventory={inventory}
                  onSaved={(bot, openChat) => {
                    saveBot(bot)
                    setMember({ id: bot.id, mode: openChat ? 'chat' : 'profile' })
                  }}
                />
              </>
            )}
          </BotsTab>
        </div>
      )}
      {workflowMounted && window.api.botStudio && (
        <>
          <div className="studio-screen" hidden={view !== 'bot-workflows' || !!workflowMember}>
            <WorkflowTab
              active={view === 'bot-workflows' && !workflowMember}
              onOpenBots={openNewBot}
              onOpenBot={(id, runId) => {
                workflowTrigger.current =
                  document.activeElement instanceof HTMLElement ? document.activeElement : null
                setWorkflowMember({ id, runId, mode: 'chat' })
                setRefresh((n) => n + 1)
              }}
            />
          </div>
          {workflowMember && view === 'bot-workflows' && pane(workflowMember, 'bot-workflows')}
        </>
      )}
    </div>
  )
}
