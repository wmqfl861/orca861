import { expect, it } from 'vitest'
import { resolveConnectorOrigin } from '../../connector-cloud/connector-origin'
import { getOrcaCloudAuthConfig, getOrcaPushGatewayUrl } from './profile-cloud-auth-config'

it('keeps cloud integrations unconfigured on a fresh packaged desktop', () => {
  expect(getOrcaCloudAuthConfig({}, true).configured).toBe(false)
  expect(resolveConnectorOrigin({}, true)).toBeNull()
  expect(getOrcaPushGatewayUrl({}, true)).toBeNull()
})

it('routes credentials and relay traffic to the operator deployment', () => {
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
