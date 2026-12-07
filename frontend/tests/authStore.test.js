import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

const apiGet = vi.fn()
const apiPost = vi.fn()

const sessionState = {
  operatorToken: '',
  adminSessionToken: '',
  operatorName: '',
}

vi.mock('../src/utils/api', () => ({
  apiClient: {
    get: apiGet,
    post: apiPost,
  },
  getOperatorToken: () => sessionState.operatorToken,
  setOperatorToken: (token) => {
    sessionState.operatorToken = token || ''
  },
  getAdminSessionToken: () => sessionState.adminSessionToken,
  setAdminSessionToken: (token) => {
    sessionState.adminSessionToken = token || ''
  },
}))

vi.mock('../src/utils/operatorSession', () => ({
  getCurrentOperatorName: () => sessionState.operatorName,
  setCurrentOperatorName: (name) => {
    sessionState.operatorName = String(name || '').trim()
  },
}))

const { useAuthStore } = await import('../src/stores/auth')

describe('auth store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    sessionState.operatorToken = ''
    sessionState.operatorName = ''
    apiGet.mockReset()
    apiPost.mockReset()
  })

  it('loads read-only auth status from the server', async () => {
    apiGet.mockResolvedValueOnce({
      data: {
        auth_enabled: true,
        authenticated: false,
        write_access: false,
        mode: 'read_only',
      },
    })

    const store = useAuthStore()
    await store.refreshStatus()

    expect(apiGet).toHaveBeenCalledWith('/auth/status', { timeout: 1500 })
    expect(store.authEnabled).toBe(true)
    expect(store.writeAccess).toBe(false)
    expect(store.isReadOnly).toBe(true)
    expect(store.mode).toBe('read_only')
  })

  it('falls back to a conservative ready state when auth status is unavailable', async () => {
    apiGet.mockRejectedValueOnce(new Error('network down'))

    const store = useAuthStore()
    const status = await store.refreshStatus()

    expect(apiGet).toHaveBeenCalledWith('/auth/status', { timeout: 1500 })
    expect(status).toEqual({
      authEnabled: true,
      authenticated: false,
      writeAccess: false,
      mode: 'status_unavailable',
    })
    expect(store.ready).toBe(true)
    expect(store.authEnabled).toBe(true)
    expect(store.writeAccess).toBe(false)
    expect(store.isReadOnly).toBe(true)
  })

  it('deduplicates overlapping auth status refreshes', async () => {
    let resolveStatus
    apiGet.mockImplementationOnce(() => new Promise((resolve) => {
      resolveStatus = resolve
    }))

    const store = useAuthStore()
    const firstRefresh = store.refreshStatus()
    const secondRefresh = store.refreshStatus()

    expect(apiGet).toHaveBeenCalledTimes(1)
    expect(store.loading).toBe(true)

    resolveStatus({
      data: {
        auth_enabled: true,
        authenticated: true,
        write_access: true,
        mode: 'authenticated',
      },
    })

    await expect(firstRefresh).resolves.toMatchObject({
      authEnabled: true,
      writeAccess: true,
    })
    await expect(secondRefresh).resolves.toMatchObject({
      authEnabled: true,
      writeAccess: true,
    })
    expect(store.loading).toBe(false)
  })

  it('persists token and operator name after a successful login', async () => {
    apiPost.mockResolvedValueOnce({
      data: {
        auth_enabled: true,
        authenticated: true,
        write_access: true,
        mode: 'authenticated',
      },
    })

    const store = useAuthStore()
    await store.login({
      operatorToken: 'secret-token',
      operatorName: 'Alice',
    })

    expect(apiPost).toHaveBeenCalledWith('/auth/login', {
      operator_token: 'secret-token',
    })
    expect(sessionState.operatorToken).toBe('secret-token')
    expect(sessionState.operatorName).toBe('Alice')
    expect(store.writeAccess).toBe(true)
    expect(store.currentOperatorName).toBe('Alice')
    expect(store.mode).toBe('authenticated')
  })
})
