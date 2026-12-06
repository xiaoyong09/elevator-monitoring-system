import { defineStore } from 'pinia'
import { ref } from 'vue'

import { apiClient as api } from '../utils/api'
import { buildLifecycleRequestParams } from '../utils/elevatorLifecycle'

function getApiErrorMessage(error, fallback = '生命周期数据读取失败') {
  const detail = error?.response?.data?.detail
  if (typeof detail === 'string' && detail.trim()) {
    return detail
  }
  if (detail?.message) {
    return detail.message
  }
  return error?.message || fallback
}

export const useElevatorLifecycleStore = defineStore('elevatorLifecycle', () => {
  const loading = ref(false)
  const detailLoading = ref(false)
  const saving = ref(false)
  const error = ref(null)
  const summary = ref({})
  const items = ref([])
  const riskQueue = ref([])
  const currentDetail = ref(null)
  let overviewRequest = null
  let overviewRequestKey = ''
  let overviewRequestSequence = 0
  let detailRequest = null
  let detailRequestKey = ''
  let detailRequestSequence = 0

  async function fetchOverview(filters = {}) {
    const params = buildLifecycleRequestParams(filters)
    const requestKey = JSON.stringify(params)
    if (overviewRequest && overviewRequestKey === requestKey) {
      return overviewRequest
    }

    const requestSequence = overviewRequestSequence + 1
    overviewRequestSequence = requestSequence
    overviewRequestKey = requestKey
    loading.value = true
    const request = (async () => {
      try {
        const { data } = await api.get('/elevator-lifecycle', { params })
        if (requestSequence === overviewRequestSequence) {
          summary.value = data?.summary || {}
          items.value = Array.isArray(data?.items) ? data.items : []
          riskQueue.value = Array.isArray(data?.risk_queue) ? data.risk_queue : []
          error.value = null
        }
        return data
      } catch (err) {
        if (requestSequence === overviewRequestSequence) {
          error.value = getApiErrorMessage(err)
        }
        return {
          summary: summary.value,
          items: items.value,
          risk_queue: riskQueue.value,
        }
      } finally {
        if (requestSequence === overviewRequestSequence) {
          loading.value = false
        }
        if (overviewRequest === request) {
          overviewRequest = null
          overviewRequestKey = ''
        }
      }
    })()

    overviewRequest = request
    return request
  }

  async function fetchDetail(elevatorId) {
    const normalizedElevatorId = String(elevatorId || '').trim()
    if (!normalizedElevatorId) {
      detailRequestSequence += 1
      detailRequest = null
      detailRequestKey = ''
      currentDetail.value = null
      detailLoading.value = false
      return null
    }
    if (detailRequest && detailRequestKey === normalizedElevatorId) {
      return detailRequest
    }

    const requestSequence = detailRequestSequence + 1
    detailRequestSequence = requestSequence
    detailRequestKey = normalizedElevatorId
    detailLoading.value = true
    const request = (async () => {
      try {
        const { data } = await api.get(`/elevator-lifecycle/${normalizedElevatorId}`)
        if (requestSequence === detailRequestSequence) {
          currentDetail.value = data
          error.value = null
        }
        return data
      } catch (err) {
        if (requestSequence === detailRequestSequence) {
          error.value = getApiErrorMessage(err, '生命周期详情读取失败')
          currentDetail.value = null
        }
        return null
      } finally {
        if (requestSequence === detailRequestSequence) {
          detailLoading.value = false
        }
        if (detailRequest === request) {
          detailRequest = null
          detailRequestKey = ''
        }
      }
    })()

    detailRequest = request
    return request
  }

  async function createEvent(payload) {
    saving.value = true
    try {
      const { data } = await api.post('/elevator-lifecycle/events', payload)
      error.value = null
      return data
    } catch (err) {
      error.value = getApiErrorMessage(err, '生命周期记录创建失败')
      return null
    } finally {
      saving.value = false
    }
  }

  async function updateEvent(eventId, payload) {
    saving.value = true
    try {
      const { data } = await api.put(`/elevator-lifecycle/events/${eventId}`, payload)
      error.value = null
      return data
    } catch (err) {
      error.value = getApiErrorMessage(err, '生命周期记录更新失败')
      return null
    } finally {
      saving.value = false
    }
  }

  async function deleteEvent(eventId) {
    saving.value = true
    try {
      await api.delete(`/elevator-lifecycle/events/${eventId}`)
      error.value = null
      return true
    } catch (err) {
      error.value = getApiErrorMessage(err, '生命周期记录删除失败')
      return false
    } finally {
      saving.value = false
    }
  }

  return {
    loading,
    detailLoading,
    saving,
    error,
    summary,
    items,
    riskQueue,
    currentDetail,
    fetchOverview,
    fetchDetail,
    createEvent,
    updateEvent,
    deleteEvent,
  }
})
