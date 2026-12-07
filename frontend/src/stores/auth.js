import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { apiClient as api, setAdminSessionToken, setOperatorToken } from '../utils/api'
import {
  getCurrentOperatorName,
  setCurrentOperatorName,
} from '../utils/operatorSession'

const AUTH_STATUS_REQUEST_TIMEOUT_MS = 1500
const AUTH_STATUS_CACHE_MS = 5000

function normalizeStatus(payload = {}) {
  return {
    authEnabled: Boolean(payload.auth_enabled),
    authenticated: Boolean(payload.authenticated),
    writeAccess: Boolean(payload.write_access),
    mode: String(payload.mode || 'open_write'),
  }
}

export const useAuthStore = defineStore('auth', () => {
  const authEnabled = ref(false)
  const authenticated = ref(false)
  const writeAccess = ref(true)
  const mode = ref('open_write')
  const role = ref('')
  const username = ref('')
  const displayName = ref('')
  const ready = ref(false)
  const loading = ref(false)
  const currentOperatorName = ref(getCurrentOperatorName())
  let statusRequest = null
  let lastStatusRefreshAt = 0

  const isReadOnly = computed(() => authEnabled.value && !writeAccess.value)

  function syncOperatorName() {
    currentOperatorName.value = getCurrentOperatorName()
  }

  function applyStatus(payload = {}) {
    const normalized = normalizeStatus(payload)
    authEnabled.value = normalized.authEnabled
    authenticated.value = normalized.authenticated
    writeAccess.value = normalized.writeAccess
    mode.value = normalized.mode
    role.value = String(payload.role || '')
    username.value = String(payload.username || '')
    displayName.value = String(payload.display_name || '')
    ready.value = true
    lastStatusRefreshAt = Date.now()
    syncOperatorName()

    if (normalized.authEnabled && !normalized.authenticated) {
      setOperatorToken('')
      setAdminSessionToken('')
    } else if (normalized.authEnabled && !normalized.writeAccess) {
      setOperatorToken('')
      if (!normalized.mode.startsWith('rbac:')) {
        setAdminSessionToken('')
      }
    }

    return normalized
  }

  function getCurrentStatus() {
    return {
      authEnabled: authEnabled.value,
      authenticated: authenticated.value,
      writeAccess: writeAccess.value,
      mode: mode.value,
    }
  }

  async function refreshStatus({ force = false } = {}) {
    if (statusRequest) {
      return statusRequest
    }

    if (!force && ready.value && Date.now() - lastStatusRefreshAt < AUTH_STATUS_CACHE_MS) {
      return getCurrentStatus()
    }

    loading.value = true
    statusRequest = (async () => {
      try {
        const { data } = await api.get('/auth/status', { timeout: AUTH_STATUS_REQUEST_TIMEOUT_MS })
        return applyStatus(data)
      } catch (e) {
        return applyStatus({
          auth_enabled: true,
          authenticated: false,
          write_access: false,
          mode: 'status_unavailable',
        })
      } finally {
        statusRequest = null
        loading.value = false
      }
    })()

    return statusRequest
  }

  async function ensureReady() {
    if (ready.value) {
      return getCurrentStatus()
    }

    return refreshStatus()
  }

  async function login({ operatorToken, operatorName }) {
    const normalizedToken = String(operatorToken || '').trim()
    const normalizedName = String(operatorName || '').trim()
    const { data } = await api.post('/auth/login', {
      operator_token: normalizedToken,
    })

    setOperatorToken(normalizedToken)
    setAdminSessionToken('')
    setCurrentOperatorName(normalizedName)
    currentOperatorName.value = normalizedName
    return applyStatus(data)
  }

  async function loginAccount({ username, password }) {
    const { data } = await api.post('/commercial/rbac/login', {
      username: String(username || '').trim(),
      password: String(password || ''),
    })

    setOperatorToken('')
    setAdminSessionToken(data.session_token || '')
    const actorName = data.account?.display_name || data.account?.username || username
    setCurrentOperatorName(actorName)
    currentOperatorName.value = actorName
    return refreshStatus({ force: true })
  }

  function handleUnauthorized() {
    setOperatorToken('')
    setAdminSessionToken('')
    authenticated.value = false
    writeAccess.value = !authEnabled.value
    mode.value = authEnabled.value ? 'read_only' : 'open_write'
    role.value = ''
    username.value = ''
    displayName.value = ''
    ready.value = true
    lastStatusRefreshAt = 0
    syncOperatorName()
  }

  async function logout() {
    try {
      await api.post('/auth/logout')
    } catch (e) {
      // keep logout best-effort; backend endpoint is stateless
    }

    handleUnauthorized()
    return refreshStatus({ force: true })
  }

  return {
    authEnabled,
    authenticated,
    writeAccess,
    mode,
    role,
    username,
    displayName,
    ready,
    loading,
    currentOperatorName,
    isReadOnly,
    applyStatus,
    refreshStatus,
    ensureReady,
    login,
    loginAccount,
    handleUnauthorized,
    logout,
  }
})
