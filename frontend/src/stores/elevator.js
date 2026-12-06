import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { apiClient as api } from '../utils/api'
import {
  deriveMonitorHealthViewModel,
  extractMonitorErrorInfo,
  normalizeMonitorDiagnosticsPayload,
} from '../utils/monitorDiagnostics'

const DIAGNOSTICS_REQUEST_TIMEOUT_MS = 8000
const DIAGNOSTICS_BATCH_WAIT_TIMEOUT_MS = 3000
const ELEVATOR_LIST_REQUEST_TIMEOUT_MS = 8000
const ELEVATOR_STATUS_REQUEST_TIMEOUT_MS = 5000

function getApiErrorMessage(error, fallback = '请求失败') {
  const detail = error?.response?.data?.detail
  if (typeof detail === 'string' && detail.trim()) {
    return detail
  }
  if (detail?.message) {
    return detail.message
  }
  if (error?.message) {
    return error.message
  }
  return fallback
}

export const useElevatorStore = defineStore('elevator', () => {
  const elevators = ref([])
  const loading = ref(false)
  const error = ref(null)
  const lastMonitorError = ref(null)
  const monitorErrorMap = ref({})
  const monitorDiagnosticsMap = ref({})
  const monitorActionStateMap = ref({})
  const monitorDiagnosticsRequests = new Map()
  let elevatorListRequestId = 0
  let elevatorListRequest = null

  const runningCount = computed(() => {
    return elevators.value.filter(e => e.is_online).length
  })

  const alarmingCount = computed(() => {
    return elevators.value.filter(e => e.state === 'alarm').length
  })

  async function fetchElevators() {
    if (elevatorListRequest) {
      return elevatorListRequest
    }

    const requestId = ++elevatorListRequestId
    loading.value = true

    const currentRequest = (async () => {
      try {
        const { data } = await api.get('/elevators', {
          timeout: ELEVATOR_LIST_REQUEST_TIMEOUT_MS,
        })
        if (requestId === elevatorListRequestId) {
          elevators.value = data
          error.value = null
        }
        return data
      } catch (e) {
        if (requestId === elevatorListRequestId) {
        error.value = getApiErrorMessage(e, '电梯数据读取失败')
        }
        return elevators.value
      }
    })()

    elevatorListRequest = currentRequest

    try {
      return await currentRequest
    } finally {
      if (requestId === elevatorListRequestId) {
        loading.value = false
      }
      if (elevatorListRequest === currentRequest) {
        elevatorListRequest = null
      }
    }
  }

  async function fetchElevatorStatus(options = {}) {
    try {
      const { data } = await api.get('/elevators/status', {
        timeout: ELEVATOR_STATUS_REQUEST_TIMEOUT_MS,
      })
      elevators.value = data
      error.value = null
      return data
    } catch (e) {
      if (options.silent) {
        return elevators.value
      }
      console.error('获取状态失败', e)
      error.value = getApiErrorMessage(e)
      return elevators.value
    }
  }

  async function getElevator(id) {
    try {
      const { data } = await api.get(`/elevators/${id}`)
      return data
    } catch (e) {
      error.value = getApiErrorMessage(e, '获取电梯信息失败')
      return null
    }
  }

  async function createElevator(elevator) {
    try {
      const { data } = await api.post('/elevators', elevator)
      elevators.value.push(data)
      return data
    } catch (e) {
      error.value = e.message
      return null
    }
  }

  async function updateElevator(id, elevator) {
    try {
      const { data } = await api.put(`/elevators/${id}`, elevator)
      const index = elevators.value.findIndex(e => e.id === id)
      if (index !== -1) {
        elevators.value[index] = data
      }
      return data
    } catch (e) {
      error.value = getApiErrorMessage(e, '保存电梯配置失败')
      return null
    }
  }

  async function deleteElevator(id) {
    try {
      await api.delete(`/elevators/${id}`)
      elevators.value = elevators.value.filter(e => e.id !== id)
      return true
    } catch (e) {
      error.value = e.message
      return false
    }
  }

  function setMonitorActionState(id, state) {
    monitorActionStateMap.value = {
      ...monitorActionStateMap.value,
      [id]: state
    }
  }

  function clearMonitorActionState(id) {
    const nextMap = { ...monitorActionStateMap.value }
    delete nextMap[id]
    monitorActionStateMap.value = nextMap
  }

  function syncElevatorOnlineStateFromDiagnostics(id, diagnostics) {
    if (!id || !diagnostics) {
      return
    }

    const index = elevators.value.findIndex(e => e.id === id)
    if (index === -1) {
      return
    }

    const effectiveOnline = diagnostics.effectiveOnline ?? (
      diagnostics.isRunning && diagnostics.latestFrameAvailable
    )
    elevators.value[index] = {
      ...elevators.value[index],
      is_online: Boolean(effectiveOnline),
    }
  }

  function setMonitorError(id, errorInfo) {
    lastMonitorError.value = errorInfo

    if (!id) {
      return
    }

    monitorErrorMap.value = {
      ...monitorErrorMap.value,
      [id]: errorInfo
    }

    if (errorInfo?.diagnostics) {
      monitorDiagnosticsMap.value = {
        ...monitorDiagnosticsMap.value,
        [id]: errorInfo.diagnostics
      }
    }
  }

  async function startMonitor(id) {
    clearMonitorError(id)
    setMonitorActionState(id, 'starting')
    try {
      await api.post(`/elevators/${id}/start`)
      const elevator = elevators.value.find(e => e.id === id)
      if (elevator) elevator.is_online = true
      await fetchMonitorDiagnostics(id)
      return true
    } catch (e) {
      const errorInfo = extractMonitorErrorInfo(e, '启动监控失败')
      error.value = errorInfo.message
      setMonitorError(id, errorInfo)
      return false
    } finally {
      clearMonitorActionState(id)
    }
  }

  async function stopMonitor(id) {
    clearMonitorError(id)
    setMonitorActionState(id, 'stopping')
    try {
      await api.post(`/elevators/${id}/stop`)
      const elevator = elevators.value.find(e => e.id === id)
      if (elevator) elevator.is_online = false
      await fetchMonitorDiagnostics(id)
      return true
    } catch (e) {
      error.value = e.message
      return false
    } finally {
      clearMonitorActionState(id)
    }
  }

  async function getStats(id) {
    try {
      const { data } = await api.get(`/elevators/${id}/stats`)
      return data
    } catch (e) {
      return null
    }
  }

  async function fetchMonitorDiagnostics(id) {
    const requestId = String(id || '').trim()
    if (!requestId) {
      return null
    }

    if (monitorDiagnosticsRequests.has(requestId)) {
      return monitorDiagnosticsRequests.get(requestId)
    }

    const request = (async () => {
      try {
        const { data } = await api.get(`/elevators/${requestId}/diagnostics`, {
          timeout: DIAGNOSTICS_REQUEST_TIMEOUT_MS,
        })
        const normalized = normalizeMonitorDiagnosticsPayload(data)
        monitorDiagnosticsMap.value = {
          ...monitorDiagnosticsMap.value,
          [requestId]: normalized
        }
        syncElevatorOnlineStateFromDiagnostics(requestId, normalized)
        if (normalized) {
          const nextErrorMap = { ...monitorErrorMap.value }
          delete nextErrorMap[requestId]
          monitorErrorMap.value = nextErrorMap
          lastMonitorError.value = null
        }
        return normalized
      } catch (e) {
        error.value = e.message
        return null
      } finally {
        monitorDiagnosticsRequests.delete(requestId)
      }
    })()

    monitorDiagnosticsRequests.set(requestId, request)
    return request
  }

  async function fetchMonitorDiagnosticsBatch(ids = [], options = {}) {
    const targetIds = ids.filter(Boolean)
    if (targetIds.length === 0) {
      return []
    }

    const requests = targetIds.map((id) => fetchMonitorDiagnostics(id))
    const waitTimeoutMs = Number(options.waitTimeoutMs ?? DIAGNOSTICS_BATCH_WAIT_TIMEOUT_MS)
    if (!Number.isFinite(waitTimeoutMs) || waitTimeoutMs <= 0) {
      return Promise.all(requests)
    }

    let timeoutId = null
    const timeout = new Promise((resolve) => {
      timeoutId = globalThis.setTimeout(() => resolve([]), waitTimeoutMs)
    })

    return Promise.race([
      Promise.all(requests),
      timeout,
    ]).finally(() => {
      if (timeoutId != null) {
        globalThis.clearTimeout(timeoutId)
      }
    })
  }

  function getMonitorDiagnostics(id) {
    return monitorDiagnosticsMap.value[id] || null
  }

  function getMonitorHealth(id, options = {}) {
    return deriveMonitorHealthViewModel(getMonitorDiagnostics(id), options)
  }

  function getMonitorError(id) {
    return monitorErrorMap.value[id] || null
  }

  function getMonitorActionState(id) {
    return monitorActionStateMap.value[id] || ''
  }

  function clearMonitorError(id) {
    if (!id) {
      lastMonitorError.value = null
      monitorErrorMap.value = {}
      return
    }

    const nextMap = { ...monitorErrorMap.value }
    delete nextMap[id]
    monitorErrorMap.value = nextMap
    lastMonitorError.value = null
  }

  function clearMonitorDiagnostics(id) {
    if (!id) {
      monitorDiagnosticsMap.value = {}
      return
    }

    const nextMap = { ...monitorDiagnosticsMap.value }
    delete nextMap[id]
    monitorDiagnosticsMap.value = nextMap
  }

  return {
    elevators,
    loading,
    error,
    lastMonitorError,
    monitorErrorMap,
    monitorDiagnosticsMap,
    monitorActionStateMap,
    runningCount,
    alarmingCount,
    fetchElevators,
    fetchElevatorStatus,
    getElevator,
    createElevator,
    updateElevator,
    deleteElevator,
    startMonitor,
    stopMonitor,
    getStats,
    fetchMonitorDiagnostics,
    fetchMonitorDiagnosticsBatch,
    getMonitorDiagnostics,
    getMonitorHealth,
    getMonitorError,
    getMonitorActionState,
    clearMonitorError,
    clearMonitorDiagnostics
  }
})
