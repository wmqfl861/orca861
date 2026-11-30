import { getAppEnvironment } from '../../shared/app-lifecycle/app-environment'
import { cleanCloudServiceOrigin } from '../../shared/network/cloud-service-url'

function isPackaged(): boolean {
  try {
    return getAppEnvironment().isPackaged()
  } catch {
    return false
  }
}

export function resolveArtifactCloudApiUrl(
  override?: string,
  env: NodeJS.ProcessEnv = process.env,
  packaged = isPackaged()
): string {
  const configured = env.ORCA_ARTIFACTS_API_URL?.trim()
  const candidate = override?.trim() || configured
  if (!candidate) {
    throw new Error('请先设置自有服务地址 ORCA_ARTIFACTS_API_URL。')
  }
  const url = new URL(candidate)
  const loopback = ['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname)
  if (
    url.protocol !== 'https:' &&
    !(url.protocol === 'http:' && loopback && !packaged)
  ) {
    throw new Error(
      'Artifact API URLs must use HTTPS; local development may use loopback HTTP.'
    )
  }
  if (
    url.username ||
    url.password ||
    url.search ||
    url.hash ||
    url.pathname !== '/'
  ) {
    throw new Error(
      'Artifact API URL must be an origin without credentials, paths, or parameters.'
    )
  }
  if (
    (!loopback || packaged) &&
    url.origin !== cleanCloudServiceOrigin(configured, !packaged)
  ) {
    throw new Error(
      'Artifact origin must match the operator-configured ORCA_ARTIFACTS_API_URL.'
    )
  }
  return url.origin
}

export function allowsArtifactCloudAuthOverride(
  env: NodeJS.ProcessEnv = process.env,
  packaged = isPackaged()
): boolean {
  return env.NODE_ENV !== 'production' && !packaged
}
