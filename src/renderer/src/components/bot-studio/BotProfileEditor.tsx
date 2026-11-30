import { useId, useState, type FormEvent } from 'react'
import { Check, FolderOpen, MessageSquare, Plus, Settings2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { LOCAL_EXECUTION_HOST_ID } from '../../../../shared/execution-host/execution-host'
import { BotIdentity } from './BotIdentity'
import { BotResources } from './BotResources'
import {
  botRequest,
  errorText,
  providerNames,
  runBotStudioAction,
  type BotInventory,
  type BotProfile,
  type Provider
} from './bot-profiles'

type EditorProps = {
  bot?: BotProfile
  inventory: BotInventory
  onSaved: (bot: BotProfile, openChat?: boolean) => void
}

export function BotProfileEditor({ bot, inventory, onSaved }: EditorProps) {
  const [provider, setProvider] = useState<Provider>(bot?.provider ?? 'codex')
  const [name, setName] = useState(bot?.name ?? '')
  const [role, setRole] = useState(bot?.role ?? '')
  const [instructions, setInstructions] = useState(bot?.instructions ?? '')
  const [permission, setPermission] = useState(bot?.permission_mode ?? 'review')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)
  const installed = inventory.capabilities[provider]?.installed
  // Each member pane owns its field IDs even when the other Orca tab stays mounted.
  const id = useId()
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy || !name.trim()) {
      return
    }
    const trigger = (event.nativeEvent as SubmitEvent).submitter
    const openChat = !bot && !!installed && (trigger?.getAttribute('value') ?? 'chat') === 'chat'
    await runBotStudioAction(
      () => {
        setBusy(true)
        setError('')
      },
      async () => {
        const { bot: updated } = await botRequest<{ bot: BotProfile }>(
          bot ? `/api/bots/${bot.id}/edit` : '/api/bots',
          {
            name: name.trim(),
            role: role.trim(),
            provider,
            instructions,
            permission_mode: permission
          }
        )
        setSaved(true)
        onSaved(updated, openChat)
      },
      (error) => setError(errorText(error)),
      () => setBusy(false)
    )
  }
  return (
    <div className="studio-scroll scrollbar-sleek">
      <div className="studio-form-body">
        <form onSubmit={save} onChange={() => setSaved(false)} className="studio-form">
          {!bot && (
            <fieldset className="studio-fieldset" disabled={busy}>
              <legend>选择 Agent</legend>
              <div className="studio-providers">
                {(Object.keys(providerNames) as Provider[]).map((key) => (
                  <label className="studio-provider" data-current={provider === key} key={key}>
                    <input
                      type="radio"
                      name={`${id}-provider`}
                      value={key}
                      aria-label={providerNames[key]}
                      checked={provider === key}
                      onChange={() => setProvider(key)}
                    />
                    <BotIdentity provider={key} size={19} />
                    <span className="studio-provider-text">
                      <strong>{providerNames[key]}</strong>
                      <small>
                        {inventory.capabilities[key]?.installed ? '已检测到 CLI' : '未检测到 CLI'}
                      </small>
                    </span>
                    <span className="studio-radio-mark" aria-hidden>
                      {provider === key && <Check />}
                    </span>
                  </label>
                ))}
              </div>
              {!installed && (
                <p className="studio-hint">
                  可以先保存配置。开始对话前，请在本机安装 {providerNames[provider]} CLI。
                </p>
              )}
            </fieldset>
          )}
          <fieldset className="studio-fieldset" disabled={busy}>
            <legend>{bot ? 'Bot 配置' : 'Bot 身份'}</legend>
            <div className="studio-fields-pair">
              <label className="studio-field">
                名称
                <Input
                  required
                  maxLength={100}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="例如，产品研究员"
                />
              </label>
              <label className="studio-field">
                职责
                <Input
                  maxLength={128}
                  value={role}
                  onChange={(e) => setRole(e.target.value)}
                  placeholder="例如，用户访谈、文档撰写"
                />
              </label>
            </div>
            <label className="studio-field">
              Agent 指令
              <Textarea
                rows={4}
                maxLength={32000}
                value={instructions}
                onChange={(e) => setInstructions(e.target.value)}
                placeholder="写下这个 Bot 的工作目标、方法和交付要求"
              />
            </label>
          </fieldset>
          <fieldset className="studio-fieldset" disabled={busy}>
            <legend>工作区权限</legend>
            <div className="studio-permissions">
              {(
                [
                  ['review', '只读'],
                  ['work', '允许编辑专属工作区']
                ] as const
              ).map(([value, label]) => (
                <label
                  key={value}
                  className="studio-permission"
                  data-current={permission === value}
                >
                  <input
                    type="radio"
                    name={`${id}-permission`}
                    checked={permission === value}
                    value={value}
                    onChange={() => setPermission(value)}
                  />
                  <span>{label}</span>
                </label>
              ))}
            </div>
          </fieldset>
          <div className="studio-form-footer">
            <Button
              type="submit"
              size="sm"
              value={bot || !installed ? 'save' : 'chat'}
              disabled={busy || !name.trim()}
            >
              {bot ? <Settings2 /> : installed ? <MessageSquare /> : <Plus />}
              {busy ? '正在保存…' : bot ? '保存配置' : installed ? '创建并对话' : '创建 Bot'}
            </Button>
            {!bot && installed && (
              <Button
                type="submit"
                size="sm"
                variant="outline"
                value="save"
                disabled={busy || !name.trim()}
              >
                仅创建
              </Button>
            )}
            {bot && saved && (
              <span role="status" className="studio-saved">
                <Check size={14} />
                配置已保存
              </span>
            )}
          </div>
        </form>
        {error && (
          <p role="alert" className="studio-inline-error">
            {error}
          </p>
        )}
        {bot && (
          <>
            <BotResources botId={bot.id} />
            {bot.profile_path && (
              <section className="studio-directory">
                <div>
                  <h3>配置目录</h3>
                  <code>{bot.profile_path}</code>
                </div>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={async () => {
                    setError('')
                    try {
                      if (
                        !(await window.api.shell.openFilePath(
                          bot.profile_path,
                          LOCAL_EXECUTION_HOST_ID
                        ))
                      ) {
                        setError('无法打开配置目录，请核对目录是否存在。')
                      }
                    } catch (e) {
                      setError(errorText(e))
                    }
                  }}
                >
                  <FolderOpen />
                  打开目录
                </Button>
              </section>
            )}
          </>
        )}
      </div>
    </div>
  )
}
