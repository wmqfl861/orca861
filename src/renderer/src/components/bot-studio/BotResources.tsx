import { useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue
} from '@/components/ui/select'
import { botRequest, errorText, runBotStudioAction } from './bot-profiles'

const kinds = { instruction: 'Agent 指令', skill: 'Skill', mcp: 'MCP', plugin: '插件' } as const
type ResourceKind = keyof typeof kinds
type Resource = { kind: ResourceKind; name: string; content: string }
const blankResource: Resource = { kind: 'skill', name: '', content: '' }

export function BotResources({ botId }: { botId: string }) {
  const path = `/api/bots/${botId}/resources`
  const [resources, setResources] = useState<Resource[] | null>(null)
  const [draft, setDraft] = useState<Resource | null>(null)
  const [editing, setEditing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)
  useEffect(() => {
    let current = true
    setError('')
    void botRequest<{ resources: Resource[] }>(path).then(
      (reply) => {
        if (current) {
          setResources(reply.resources)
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
  }, [path, reload])

  async function save(event: React.FormEvent) {
    event.preventDefault()
    if (!draft || busy) {
      return
    }
    if (!editing && resources?.some((r) => r.kind === draft.kind && r.name === draft.name)) {
      setError('同类型下已有这个名称。请在资源列表中打开它进行编辑。')
      return
    }
    await runBotStudioAction(
      () => {
        setBusy(true)
        setError('')
      },
      async () => {
        const { resource } = await botRequest<{ resource: Resource }>(path, draft)
        setResources((items) => [
          ...(items ?? []).filter((r) => r.kind !== resource.kind || r.name !== resource.name),
          resource
        ])
        setDraft(null)
      },
      (error) => setError(errorText(error)),
      () => setBusy(false)
    )
  }

  async function remove() {
    if (!draft || busy) {
      return
    }
    await runBotStudioAction(
      () => {
        setBusy(true)
        setError('')
      },
      async () => {
        await botRequest(`${path}/remove`, { kind: draft.kind, name: draft.name })
        setResources((items) =>
          (items ?? []).filter((r) => r.kind !== draft.kind || r.name !== draft.name)
        )
        setDraft(null)
      },
      (error) => setError(errorText(error)),
      () => setBusy(false)
    )
  }

  return (
    <section className="studio-resources space-y-3">
      <div className="flex items-center justify-between gap-3">
        <h3 className="font-semibold">专属资源</h3>
        {!draft && (
          <Button
            size="sm"
            variant="outline"
            disabled={!resources}
            onClick={() => {
              setEditing(false)
              setError('')
              setDraft({ ...blankResource })
            }}
          >
            添加资源
          </Button>
        )}
      </div>
      {resources?.length === 0 && !draft && (
        <p className="text-sm text-muted-foreground">还没有专属 Skill、MCP、插件或附加指令。</p>
      )}
      {resources?.map((item) => (
        <Button
          key={`${item.kind}/${item.name}`}
          variant="ghost"
          size="sm"
          disabled={busy}
          onClick={() => {
            setEditing(true)
            setError('')
            setDraft(item)
          }}
        >
          {kinds[item.kind]} · {item.name}
        </Button>
      ))}
      {draft && (
        <form onSubmit={save} className="space-y-3 rounded-md border border-border p-4">
          <div className="flex flex-wrap gap-2">
            <Select
              value={draft.kind}
              disabled={busy || editing}
              onValueChange={(kind: ResourceKind) => setDraft({ ...draft, kind })}
            >
              <SelectTrigger aria-label="资源类型">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {Object.entries(kinds).map(([value, label]) => (
                  <SelectItem key={value} value={value}>
                    {label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Input
              className="min-w-40 flex-1"
              value={draft.name}
              maxLength={48}
              pattern="[a-z0-9][a-z0-9\-]{0,47}"
              title="1 至 48 个小写字母、数字或短横线"
              aria-label="资源名称"
              placeholder="资源名称，如 release-notes"
              required
              disabled={busy || editing}
              onChange={(e) => setDraft({ ...draft, name: e.target.value })}
            />
          </div>
          <Textarea
            variant="code"
            aria-label="资源内容"
            value={draft.content}
            placeholder={
              draft.kind === 'mcp'
                ? '{"url":"https://example.com/mcp"}'
                : draft.kind === 'plugin'
                  ? '{"ref":"id@market"} 或 {"ref":"local-id"}'
                  : '输入指令或 SKILL.md 内容'
            }
            required
            disabled={busy}
            onChange={(e) => setDraft({ ...draft, content: e.target.value })}
          />
          <div className="flex gap-2">
            <Button size="sm" disabled={busy} type="submit">
              保存资源
            </Button>
            <Button
              size="sm"
              variant="ghost"
              type="button"
              disabled={busy}
              onClick={() => {
                setError('')
                setDraft(null)
              }}
            >
              取消
            </Button>
            {editing && (
              <Button
                size="sm"
                variant="ghost"
                className="ml-auto text-destructive"
                type="button"
                disabled={busy}
                onClick={remove}
              >
                移除资源
              </Button>
            )}
          </div>
        </form>
      )}
      {error && (
        <div role="alert" className="text-sm text-destructive">
          {error}{' '}
          {!resources && (
            <Button size="xs" variant="outline" onClick={() => setReload((r) => r + 1)}>
              重试
            </Button>
          )}
        </div>
      )}
    </section>
  )
}
