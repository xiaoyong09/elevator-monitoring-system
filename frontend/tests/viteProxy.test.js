import { describe, expect, it } from 'vitest'

import config, {
  BACKEND_HTTP_TARGET,
  BACKEND_PROXY_BACKOFF_MS,
  BACKEND_WS_TARGET,
  isBackendProxyConnectionError,
  isBackendProxyUnavailable,
  markBackendProxyUnavailable,
  resetBackendProxyBackoff,
  writeBackendUnavailableResponse,
} from '../vite.config'

describe('vite development proxy', () => {
  it('pins api and websocket proxy targets to the backend IPv4 loopback', () => {
    expect(config.server.proxy['/api']).toMatchObject({
      target: BACKEND_HTTP_TARGET,
      changeOrigin: true,
    })
    expect(config.server.proxy['/ws']).toMatchObject({
      target: BACKEND_WS_TARGET,
      ws: true,
    })
  })

  it('returns a structured 503 response while the backend is unavailable', () => {
    const res = {
      headersSent: false,
      writableEnded: false,
      writeHead(statusCode, headers) {
        this.statusCode = statusCode
        this.headers = headers
        return this
      },
      end(body) {
        this.body = body
        this.writableEnded = true
      },
    }

    expect(writeBackendUnavailableResponse({ url: '/api/auth/status' }, res)).toBe(true)

    const payload = JSON.parse(res.body)
    expect(res.statusCode).toBe(503)
    expect(res.headers['Content-Type']).toContain('application/json')
    expect(payload.detail).toMatchObject({
      code: 'backend_unavailable',
      path: '/api/auth/status',
      target: BACKEND_HTTP_TARGET,
      retry_after_ms: BACKEND_PROXY_BACKOFF_MS,
    })
    expect(payload.detail.message).toContain('后端未就绪/不可用')
  })

  it('tracks a short proxy backoff after backend connection errors', () => {
    resetBackendProxyBackoff()

    expect(isBackendProxyConnectionError({ code: 'ECONNREFUSED' })).toBe(true)
    expect(isBackendProxyConnectionError({ message: 'validation failed' })).toBe(false)
    expect(isBackendProxyUnavailable(1000)).toBe(false)

    markBackendProxyUnavailable(1000)

    expect(isBackendProxyUnavailable(1000)).toBe(true)
    expect(isBackendProxyUnavailable(1000 + BACKEND_PROXY_BACKOFF_MS - 1)).toBe(true)
    expect(isBackendProxyUnavailable(1000 + BACKEND_PROXY_BACKOFF_MS + 1)).toBe(false)
  })
})
