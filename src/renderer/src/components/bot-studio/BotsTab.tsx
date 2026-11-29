import { useState, type ReactNode } from 'react'
import { Bot, ChevronDown, Plus, Search, Settings2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { BotIdentity } from './BotIdentity'
import { memberLabel } from './workflow-model'
import { providerNames, type BotInventory } from './bot-profiles'

type BotsTabProps = {
  inventory: BotInventory
  selectedId?: string
  onNew: () => void
  onOpen: (id: string, mode: 'chat' | 'profile') => void
  children: ReactNode
}

export function BotsTab({ inventory, selectedId, onNew, onOpen, children }: BotsTabProps) {
  const [filter, setFilter] = useState('')
  const [expanded, setExpanded] = useState(false)
  const search = filter.trim().toLocaleLowerCase()
  const bots = inventory.bots.filter((bot) =>
    [bot.name, bot.role, providerNames[bot.provider]].some((v) => v?.toLocaleLowerCase().includes(search))
  )
  function open(id: string, mode: 'chat' | 'profile') {
    setExpanded(false)
    onOpen(id, mode)
  }
  return (
    <div className="studio-split">
      <aside className="studio-roster" aria-label="Bot 导航" data-expanded={expanded}>
        <div className="studio-roster-head">
          <h2><Bot size={16} aria-hidden /> 我的 Bot <span className="studio-count">{inventory.bots.length}</span></h2>
          <div className="studio-actions">
            <Button type="button" size="icon-sm" variant="ghost" aria-label="创建 Bot" title="创建 Bot"
              onClick={() => { setExpanded(false); onNew() }}><Plus /></Button>
            <Button type="button" size="icon-sm" variant="ghost" className="studio-roster-toggle"
              aria-label={expanded ? '收起 Bot 列表' : '展开 Bot 列表'} aria-expanded={expanded}
              aria-controls="studio-roster-list" onClick={() => setExpanded(!expanded)}><ChevronDown /></Button>
          </div>
        </div>
        <div className="studio-roster-body" id="studio-roster-list">
          {inventory.bots.length > 0 && (
            <div className="studio-search"><Search size={14} aria-hidden />
              <Input type="search" aria-label="搜索 Bot" placeholder="搜索名称、职责或 Agent"
                value={filter} onChange={(e) => setFilter(e.target.value)} />
            </div>
          )}
          <ul aria-label="Bot 列表" className="studio-rows scrollbar-sleek">
            {bots.map((bot) => {
              const name = memberLabel(bot, inventory.bots)
              return (
                <li className="studio-row" key={bot.id} data-current={selectedId === bot.id}>
                  <button type="button" className="studio-row-open" aria-current={selectedId === bot.id ? 'true' : undefined}
                    title={name} aria-label={`打开 ${name} 的 ${providerNames[bot.provider]} 对话`} onClick={() => open(bot.id, 'chat')}>
                    <BotIdentity provider={bot.provider} size={16} />
                    <span className="studio-row-copy"><strong>{name}</strong><small>{bot.role || providerNames[bot.provider]}</small></span>
                  </button>
                  <Button variant="ghost" size="icon-sm" className="studio-row-settings" aria-label={`配置 ${name}`}
                    title={`配置 ${name}`} onClick={() => open(bot.id, 'profile')}><Settings2 /></Button>
                </li>
              )
            })}
          </ul>
          {!bots.length && <p className="studio-list-empty">{search ? '没有匹配的 Bot。' : '创建后，你的 Bot 会出现在这里。'}</p>}
        </div>
      </aside>
      <div className="studio-detail">{children}</div>
    </div>
  )
}
