import axios from 'axios'
import { createBackendHealthVerifier } from './backendHealthVerifier'
import {
  isBackendReconnectError,
  markBackendAvailable,
  markBackendUnavailable,
} from './backendConnection'

const OPERATOR_TOKEN_STORAGE_KEY = 'elevatorOperatorToken'
const ADMIN_SESSION_STORAGE_KEY = 'elevatorAdminSessionToken'

export const apiClient = axios.create({
  baseURL: '/api',
  timeout: 10000,
})
const healthClient = axios.create({ baseURL: '/api', timeout: 2500 })
const healthVerifier = createBackendHealthVerifier({
  probe: async () => {
    const response = await healthClient.get('/system/health')
    if (response.data?.status !== 'healthy') throw new Error('Health probe is not ready')
  },
  unavailable: markBackendUnavailable,
  available: markBackendAvailable,
})

function getStorage() {
  if (typeof window === 'undefined') {
    return null
  }

  return window.localStorage
}

export function getOperatorToken() {
  try {
    return getStorage()?.getItem(OPERATOR_TOKEN_STORAGE_KEY) || ''
  } catch (e) {
    return ''
  }
}

export function setOperatorToken(token) {
  try {
    const storage = getStorage()
    if (!storage) {
      return
    }

    if (token) {
      storage.setItem(OPERATOR_TOKEN_STORAGE_KEY, token)
    } else {
      storage.removeItem(OPERATOR_TOKEN_STORAGE_KEY)
    }
  } catch (e) {
    // ignore localStorage errors in unsupported environments
  }
}

export function getAdminSessionToken() {
  try {
    return getStorage()?.getItem(ADMIN_SESSION_STORAGE_KEY) || ''
  } catch (e) {
    return ''
  }
}

export function setAdminSessionToken(token) {
  try {
    const storage = getStorage()
    if (!storage) {
      return
    }
    if (token) {
      storage.setItem(ADMIN_SESSION_STORAGE_KEY, token)
    } else {
      storage.removeItem(ADMIN_SESSION_STORAGE_KEY)
    }
  } catch (e) {
    // ignore localStorage errors in unsupported environments
  }
}

function buildLoginRedirectPath() {
  if (typeof window === 'undefined') {
    return '/login'
  }

  const currentPath = `${window.location.pathname || '/'}${window.location.search || ''}${window.location.hash || ''}`
  const safeCurrentPath = currentPath.startsWith('/') ? currentPath : '/'
  return `/login?redirect=${encodeURIComponent(safeCurrentPath)}`
}

apiClient.interceptors.request.use((config) => {
  const token = getOperatorToken()
  const adminSession = getAdminSessionToken()
  if (token) {
    config.headers = config.headers || {}
    config.headers['X-Operator-Token'] = token
  }
  if (adminSession) {
    config.headers = config.headers || {}
    config.headers['X-Admin-Session'] = adminSession
  }
  return config
})

apiClient.interceptors.response.use(
  (response) => {
    healthVerifier.recovered()
    return response
  },
  (error) => {
    const status = error?.response?.status
    const requestUrl = String(error?.config?.url || '')

    if (isBackendReconnectError(error)) {
      healthVerifier.verify(error)
    }

    if (
      status === 401
      && !requestUrl.includes('/auth/login')
      && !requestUrl.includes('/commercial/rbac/login')
    ) {
      setOperatorToken('')
      setAdminSessionToken('')
      if (typeof window !== 'undefined' && window.location.pathname !== '/login') {
        window.location.assign(buildLoginRedirectPath())
      }
    }

    return Promise.reject(error)
  }
)

export function buildApiUrl(path) {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`
  const origin = typeof window !== 'undefined' && window.location?.origin
    ? window.location.origin
    : 'http://localhost'
  return new URL(normalizedPath, origin).toString()
}

export function buildWsUrl(path) {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${protocol}//${window.location.host}${normalizedPath}`
}
