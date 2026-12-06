import { reactive, readonly } from 'vue'

export const BACKEND_RECONNECT_INTERVAL_MS = 12_000

const INITIAL_STATE = {
  status: 'online',
  reconnecting: false,
  message: '',
  failureCount: 0,
  lastFailureAt: 0,
  lastRecoveredAt: 0,
  nextRetryAt: 0,
}

const backendConnectionState = reactive({ ...INITIAL_STATE })

function normalizeText(value) {
  if (value == null) {
    return ''
  }

  if (typeof value === 'string') {
    return value
  }

  try {
    return JSON.stringify(value)
  } catch (_error) {
    return String(value)
  }
}

function getErrorResponseText(error) {
  const data = error?.response?.data
  const detail = data?.detail
  return [
    error?.code,
    error?.message,
    normalizeText(detail?.message || detail),
    normalizeText(data),
  ].filter(Boolean).join(' ')
}

export function getBackendConnectionState() {
  return readonly(backendConnectionState)
}

export function getBackendConnectionSnapshot() {
  return { ...backendConnectionState }
}

export function resetBackendConnectionState() {
  Object.assign(backendConnectionState, INITIAL_STATE)
}

export function isBackendReconnectError(error) {
  const status = Number(error?.response?.status || 0)
  const message = getErrorResponseText(error)
  const detailCode = String(error?.response?.data?.detail?.code || '').toLowerCase()

  // A 503 from an application endpoint can mean a missing frame or a
  // temporary monitor condition while the API process itself is healthy.
  // Only the proxy's explicit backend_unavailable response should take the
  // whole UI into reconnect mode.
  if (status === 503) {
    return detailCode === 'backend_unavailable' || /backend[_ -]?unavailable|后端未就绪|后端.*不可用/i.test(message)
  }

  if (status === 502 || status === 504) {
    return true
  }

  if (status === 500) {
    return /ECONNREFUSED|ECONNRESET|ERR_CONNECTION_REFUSED|http proxy error|trying to proxy/i.test(message)
  }

  if (error?.isAxiosError && !error?.response) {
    return true
  }

  return /ECONNREFUSED|ECONNRESET|ERR_CONNECTION_REFUSED|Network Error|Failed to fetch/i.test(message)
}

export function getBackendReconnectMessage(error) {
  const message = getErrorResponseText(error)
  const detailMessage = normalizeText(error?.response?.data?.detail?.message).trim()

  if (/backend_unavailable|后端未就绪|后端.*不可用/i.test(message)) {
    return detailMessage || '后端未就绪/不可用，请确认本机 8000 端口服务已启动'
  }

  if (/ECONNREFUSED|ERR_CONNECTION_REFUSED/i.test(message)) {
    return '后端服务暂时不可达，正在等待端口恢复'
  }

  if (/ECONNRESET/i.test(message)) {
    return '后端连接被重置，通常是服务正在重启'
  }

  if (/timeout|ECONNABORTED/i.test(message)) {
    return '后端响应超时，已切换到低频探活'
  }

  return '后端重连中，实时刷新已暂停'
}

export function shouldSkipBackendRefresh(now = Date.now()) {
  return backendConnectionState.reconnecting && now < backendConnectionState.nextRetryAt
}

export function getBackendReconnectDelayMs(now = Date.now()) {
  if (!backendConnectionState.reconnecting) {
    return BACKEND_RECONNECT_INTERVAL_MS
  }

  return Math.max(1_000, backendConnectionState.nextRetryAt - now)
}

export function markBackendUnavailable(error, options = {}) {
  const now = Number(options.now || Date.now())
  backendConnectionState.status = 'reconnecting'
  backendConnectionState.reconnecting = true
  backendConnectionState.message = options.message || getBackendReconnectMessage(error)
  backendConnectionState.failureCount += 1
  backendConnectionState.lastFailureAt = now
  backendConnectionState.nextRetryAt = now + BACKEND_RECONNECT_INTERVAL_MS
}

export function markBackendAvailable(options = {}) {
  const wasReconnecting = backendConnectionState.reconnecting
  const now = Number(options.now || Date.now())
  backendConnectionState.status = 'online'
  backendConnectionState.reconnecting = false
  backendConnectionState.message = ''
  backendConnectionState.failureCount = 0
  backendConnectionState.nextRetryAt = 0

  if (wasReconnecting || options.forceRecoveredAt) {
    backendConnectionState.lastRecoveredAt = now
  }
}
