import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { apiClient as api } from '../utils/api'
import { buildWorkOrderQuickFilterStats } from '../utils/workOrderFollowup'

const WORK_ORDER_LIST_REQUEST_TIMEOUT_MS = 8000

function buildRequestKey(params = {}) {
  return JSON.stringify(
    Object.entries(params || {})
      .filter(([, value]) => value !== undefined && value !== null && value !== '')
      .sort(([leftKey], [rightKey]) => leftKey.localeCompare(rightKey)),
  )
}

export const useWorkOrderStore = defineStore('workOrder', () => {
  const workOrders = ref([])
  const loading = ref(false)
  const error = ref(null)
  const summary = computed(() => buildWorkOrderQuickFilterStats(workOrders.value))
  const listRequests = new Map()
  let listRequestId = 0

  function upsertWorkOrder(nextWorkOrder) {
    if (!nextWorkOrder?.id) {
      return nextWorkOrder
    }

    const index = workOrders.value.findIndex((item) => item.id === nextWorkOrder.id)
    if (index === -1) {
      workOrders.value = [nextWorkOrder, ...workOrders.value]
      return nextWorkOrder
    }

    workOrders.value[index] = {
      ...workOrders.value[index],
      ...nextWorkOrder,
    }
    return workOrders.value[index]
  }

  async function fetchWorkOrders(params = {}) {
    const requestKey = buildRequestKey(params)
    if (listRequests.has(requestKey)) {
      return listRequests.get(requestKey)
    }

    const requestId = ++listRequestId
    loading.value = true
    const request = (async () => {
      try {
        const { data } = await api.get('/work-orders', {
          params,
          timeout: WORK_ORDER_LIST_REQUEST_TIMEOUT_MS,
        })
        if (requestId === listRequestId) {
          workOrders.value = data
          error.value = null
        }
        return data
      } catch (e) {
        if (requestId === listRequestId) {
          error.value = e.message
        }
        return workOrders.value
      } finally {
        listRequests.delete(requestKey)
        if (requestId === listRequestId) {
          loading.value = false
        }
      }
    })()

    listRequests.set(requestKey, request)
    return request
  }

  async function getWorkOrder(id) {
    try {
      const { data } = await api.get(`/work-orders/${id}`)
      error.value = null
       upsertWorkOrder(data)
      return data
    } catch (e) {
      error.value = e.message
      return null
    }
  }

  async function assignWorkOrder(id, payload) {
    try {
      const { data } = await api.post(`/work-orders/${id}/assign`, payload)
      error.value = null
      return upsertWorkOrder(data)
    } catch (e) {
      error.value = e.message
      return null
    }
  }

  async function updateWorkOrderStatus(id, payload) {
    try {
      const { data } = await api.post(`/work-orders/${id}/status`, payload)
      error.value = null
      return upsertWorkOrder(data)
    } catch (e) {
      error.value = e.message
      return null
    }
  }

  async function addWorkOrderNote(id, payload) {
    try {
      const { data } = await api.post(`/work-orders/${id}/notes`, payload)
      error.value = null
      return upsertWorkOrder(data)
    } catch (e) {
      error.value = e.message
      return null
    }
  }

  async function remindWorkOrder(id, payload) {
    try {
      const { data } = await api.post(`/work-orders/${id}/remind`, payload)
      error.value = null
      return upsertWorkOrder(data)
    } catch (e) {
      error.value = e.message
      return null
    }
  }

  return {
    workOrders,
    loading,
    error,
    summary,
    fetchWorkOrders,
    getWorkOrder,
    assignWorkOrder,
    updateWorkOrderStatus,
    addWorkOrderNote,
    remindWorkOrder,
  }
})
