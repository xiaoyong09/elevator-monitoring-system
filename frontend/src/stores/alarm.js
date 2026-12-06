import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { apiClient as api } from '../utils/api'

const ALARM_LIST_REQUEST_TIMEOUT_MS = 8000
const ALARM_LIST_FAILED_MESSAGE = '\u544a\u8b66\u6570\u636e\u8bfb\u53d6\u5931\u8d25'

function getApiErrorMessage(error, fallback = ALARM_LIST_FAILED_MESSAGE) {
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

export const useAlarmStore = defineStore('alarm', () => {
  const alarms = ref([])
  const loading = ref(false)
  const listError = ref(null)
  const stats = ref(null)
  const trendReport = ref(null)
  const trendLoading = ref(false)
  const actionError = ref('')
  let alarmListRequestId = 0

  const pendingCount = computed(() => {
    return alarms.value.filter(a => a.status === 'pending').length
  })

  const todayCount = computed(() => {
    const today = new Date().toDateString()
    return alarms.value.filter(a => {
      const alarmDate = new Date(a.occurred_at).toDateString()
      return alarmDate === today
    }).length
  })

  async function fetchAlarms(params = {}) {
    const requestId = ++alarmListRequestId
    loading.value = true
    try {
      const { data } = await api.get('/alarms', {
        params,
        timeout: ALARM_LIST_REQUEST_TIMEOUT_MS,
      })
      if (requestId === alarmListRequestId) {
        alarms.value = data
        listError.value = null
      }
      return data
    } catch (e) {
      if (requestId === alarmListRequestId) {
        listError.value = getApiErrorMessage(e)
      }
      return alarms.value
    } finally {
      if (requestId === alarmListRequestId) {
        loading.value = false
      }
    }
  }

  async function fetchPendingAlarms() {
    try {
      const { data } = await api.get('/alarms/pending')
      return data
    } catch (e) {
      return []
    }
  }

  async function fetchStats(days = 30) {
    try {
      const { data } = await api.get('/alarms/stats', { params: { days } })
      stats.value = data
      return data
    } catch (e) {
      return null
    }
  }

  async function fetchTrend(params = {}) {
    trendLoading.value = true
    try {
      const { data } = await api.get('/alarms/trend', { params })
      trendReport.value = data
      return data
    } catch (e) {
      trendReport.value = null
      return null
    } finally {
      trendLoading.value = false
    }
  }

  async function startHandle(id, handler = '', note = '') {
    actionError.value = ''
    try {
      await api.post(`/alarms/${id}/start-handle`, { handler, note }, { timeout: 15000 })
      const alarm = alarms.value.find(a => a.id === id)
      if (alarm) {
        alarm.status = 'handling'
        if (handler) {
          alarm.handler = handler
        }
        if (note) {
          alarm.handle_note = note
        }
      }
      return true
    } catch (e) {
      actionError.value = e?.response?.data?.detail?.message || e?.message || ''
      return false
    }
  }

  async function resolveAlarm(id, handler = '', note = '') {
    actionError.value = ''
    try {
      await api.post(`/alarms/${id}/resolve`, { handler, note }, { timeout: 15000 })
      const alarm = alarms.value.find(a => a.id === id)
      if (alarm) {
        alarm.status = 'resolved'
        if (handler) {
          alarm.handler = handler
        }
        if (note) {
          alarm.handle_note = note
        }
      }
      return true
    } catch (e) {
      actionError.value = e?.response?.data?.detail?.message || e?.message || ''
      return false
    }
  }

  async function closeAlarm(id) {
    try {
      await api.post(`/alarms/${id}/close`)
      const alarm = alarms.value.find(a => a.id === id)
      if (alarm) alarm.status = 'closed'
      return true
    } catch (e) {
      return false
    }
  }

  function addAlarm(alarm) {
    alarms.value.unshift(alarm)
  }

  return {
    alarms,
    loading,
    listError,
    stats,
    trendReport,
    trendLoading,
    actionError,
    pendingCount,
    todayCount,
    fetchAlarms,
    fetchPendingAlarms,
    fetchStats,
    fetchTrend,
    startHandle,
    resolveAlarm,
    closeAlarm,
    addAlarm
  }
})
