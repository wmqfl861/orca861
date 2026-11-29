import { cleanCloudServiceOrigin } from '../../../shared/network/cloud-service-url'

export function publicSiteUrl(path: string): string | null {
  const origin = cleanCloudServiceOrigin(process.env.ORCA_PUBLIC_SITE_URL, false)
  return origin ? new URL(path, origin).href : null
}
