import { describe, expect, it } from 'vitest'
import { isBackendReconnectError } from './backendConnection'

describe('backend connection error classification', () => {
  it('does not treat a monitor-level 503 as a backend outage', () => {
    expect(isBackendReconnectError({
      response: {
        status: 503,
        data: { detail: { code: 'snapshot_read_failed', message: 'frame unavailable' } },
      },
    })).toBe(false)
  })

  it('treats the proxy backend_unavailable response as an outage', () => {
    expect(isBackendReconnectError({
      response: {
        status: 503,
        data: { detail: { code: 'backend_unavailable', message: 'backend unavailable' } },
      },
    })).toBe(true)
  })
})
