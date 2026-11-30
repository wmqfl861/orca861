import { afterEach, describe, expect, it } from 'vitest'
import { installFakeAppEnvironment } from '../../../../config/scripts/test-runtime/environment/vitest-host-ports-setup'
import { hasAppEnvironment } from '../../../shared/app-lifecycle/app-environment'
import { resolveConnectorOrigin } from '../../connector-cloud/connector-origin'
import {
  allowsPlaintextOrcaCloudSession,
  getOrcaCloudAuthConfig,
  getOrcaPushGatewayUrl,
  isOrcaCloudDevAuthEnabled
} from './profile-cloud-auth-config'

const DEV_OVERRIDES = {
  ORCA_CLOUD_API_URL: 'http://127.0.0.1:8787',
  ORCA_CLOUD_CLIENT_ID: 'local-client',
  ORCA_CLOUD_DEV_AUTH: '1',
  ORCA_CLOUD_ALLOW_PLAINTEXT_SESSION: '1'
}

describe('operator-configured Orca cloud endpoints', () => {
  afterEach(() => installFakeAppEnvironment())

  it('does not enable public cloud services by default in a packaged desktop', () => {
    installFakeAppEnvironment({ isPackaged: () => true })
    expect(getOrcaCloudAuthConfig({})).toMatchObject({ configured: false })
    expect(resolveConnectorOrigin({}, true)).toBeNull()
    expect(getOrcaPushGatewayUrl({}, true)).toBeNull()
  })

  it('routes credentials, connector, and push traffic to the operator deployment', () => {
    const env = {
      ORCA_CLOUD_API_URL: 'https://login.example.test',
      ORCA_CLOUD_CLIENT_ID: 'desktop',
      ORCA_RELAY_URL: 'https://relay.example.test',
      ORCA_CONNECTOR_URL: 'https://connector.example.test',
      ORCA_PUSH_GATEWAY_URL: 'https://push.example.test'
    }
    expect(getOrcaCloudAuthConfig(env, true)).toMatchObject({
      configured: true,
      config: {
        sessionEndpoint: 'https://login.example.test/v1/desktop/auth/session',
        relayDirectorUrl: 'https://relay.example.test'
      }
    })
    expect(resolveConnectorOrigin(env, true)).toBe('https://connector.example.test')
    expect(getOrcaPushGatewayUrl(env, true)).toBe('https://push.example.test')
  })

  it('refuses development auth and plaintext sessions in a packaged host', () => {
    installFakeAppEnvironment({ isPackaged: () => true })
    expect(isOrcaCloudDevAuthEnabled(DEV_OVERRIDES)).toBe(false)
    expect(allowsPlaintextOrcaCloudSession(DEV_OVERRIDES)).toBe(false)
    expect(getOrcaCloudAuthConfig(DEV_OVERRIDES)).toMatchObject({ configured: false })
    expect(getOrcaPushGatewayUrl({ ORCA_PUSH_GATEWAY_URL: 'http://127.0.0.1:9000' })).toBeNull()
  })

  it('allows loopback development overrides only in an unpackaged host', () => {
    installFakeAppEnvironment({ isPackaged: () => false })
    expect(isOrcaCloudDevAuthEnabled(DEV_OVERRIDES)).toBe(true)
    expect(allowsPlaintextOrcaCloudSession(DEV_OVERRIDES)).toBe(true)
    expect(getOrcaCloudAuthConfig(DEV_OVERRIDES)).toMatchObject({
      configured: true,
      config: { apiBaseUrl: 'http://127.0.0.1:8787', clientId: 'local-client' }
    })
    expect(getOrcaCloudAuthConfig({})).toMatchObject({ configured: false })
  })

  it('reads as unpackaged when no app environment is installed', () => {
    Reflect.deleteProperty(globalThis, Symbol.for('orca.host.appEnvironment'))
    expect(hasAppEnvironment()).toBe(false)
    expect(isOrcaCloudDevAuthEnabled(DEV_OVERRIDES)).toBe(true)
    expect(getOrcaCloudAuthConfig({})).toMatchObject({ configured: false })
  })
})
