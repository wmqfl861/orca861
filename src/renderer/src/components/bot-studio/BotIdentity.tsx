import { AgentIcon } from '@/components/agent/icons/AgentIcon'
import type { Provider } from './bot-profiles'

export function BotIdentity({ provider, size = 18 }: { provider: Provider; size?: number }) {
  return (
    <span className="studio-identity" aria-hidden="true">
      {provider === 'zcode' ? (
        <span className="studio-zcode" style={{ fontSize: size }}>Z</span>
      ) : (
        <AgentIcon agent={provider} size={size} />
      )}
    </span>
  )
}
