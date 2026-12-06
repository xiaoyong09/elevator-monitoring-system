import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

const { apiGet, apiPost } = vi.hoisted(() => ({
  apiGet: vi.fn(),
  apiPost: vi.fn(),
}))

vi.mock('../src/utils/api', () => ({
  apiClient: {
    get: apiGet,
    post: apiPost,
  },
}))

import { useWorkOrderStore } from '../src/stores/workOrder'

describe('useWorkOrderStore action helpers', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    apiGet.mockReset()
    apiPost.mockReset()
  })

  it('deduplicates overlapping work-order list reads with the same params', async () => {
    let resolveList
    apiGet.mockImplementationOnce(() => new Promise((resolve) => {
      resolveList = resolve
    }))

    const store = useWorkOrderStore()
    const firstRead = store.fetchWorkOrders({ status: 'pending', assignee_id: 'a-1' })
    const secondRead = store.fetchWorkOrders({ assignee_id: 'a-1', status: 'pending' })

    expect(apiGet).toHaveBeenCalledTimes(1)
    expect(store.loading).toBe(true)

    resolveList({
      data: [{ id: 'wo-1', status: 'pending', assignee_id: 'a-1' }],
    })

    await expect(firstRead).resolves.toEqual([{ id: 'wo-1', status: 'pending', assignee_id: 'a-1' }])
    await expect(secondRead).resolves.toEqual([{ id: 'wo-1', status: 'pending', assignee_id: 'a-1' }])
    expect(store.workOrders).toEqual([{ id: 'wo-1', status: 'pending', assignee_id: 'a-1' }])
    expect(store.loading).toBe(false)
  })

  it('keeps newer filtered work-order results when an older list read finishes later', async () => {
    let resolveAll
    let resolveFiltered
    apiGet.mockImplementation((_url, options = {}) => {
      if (options.params?.status === 'pending') {
        return new Promise((resolve) => {
          resolveFiltered = resolve
        })
      }
      return new Promise((resolve) => {
        resolveAll = resolve
      })
    })

    const store = useWorkOrderStore()
    const allRead = store.fetchWorkOrders()
    const filteredRead = store.fetchWorkOrders({ status: 'pending' })

    resolveFiltered({
      data: [{ id: 'wo-filtered', status: 'pending' }],
    })
    await filteredRead

    expect(store.workOrders).toEqual([{ id: 'wo-filtered', status: 'pending' }])
    expect(store.loading).toBe(false)

    resolveAll({
      data: [{ id: 'wo-all', status: 'resolved' }],
    })
    await allRead

    expect(apiGet).toHaveBeenCalledTimes(2)
    expect(store.workOrders).toEqual([{ id: 'wo-filtered', status: 'pending' }])
  })

  it('updates cached work order after assignment', async () => {
    apiPost.mockResolvedValue({
      data: {
        id: 'wo-1',
        status: 'notified',
        assignee_id: 'assignee-1',
        assignee_name: '派单员甲',
        notes: '改派到现场值守',
        reminder_count: 0,
        timeline: [],
      },
    })

    const store = useWorkOrderStore()
    store.workOrders = [
      {
        id: 'wo-1',
        status: 'pending',
        assignee_id: '',
        assignee_name: '',
        notes: '',
        reminder_count: 0,
        timeline: [],
      },
    ]

    const result = await store.assignWorkOrder('wo-1', {
      assignee_id: 'assignee-1',
      notify: true,
      note: '改派到现场值守',
    })

    expect(apiPost).toHaveBeenCalledWith('/work-orders/wo-1/assign', {
      assignee_id: 'assignee-1',
      notify: true,
      note: '改派到现场值守',
    })
    expect(result.status).toBe('notified')
    expect(store.workOrders[0].assignee_name).toBe('派单员甲')
    expect(store.workOrders[0].status).toBe('notified')
  })

  it('updates cached work order after status transition', async () => {
    apiPost.mockResolvedValue({
      data: {
        id: 'wo-1',
        status: 'resolved',
        notes: '已恢复运行',
        reminder_count: 0,
        timeline: [],
      },
    })

    const store = useWorkOrderStore()
    store.workOrders = [{ id: 'wo-1', status: 'handling', notes: '', reminder_count: 0, timeline: [] }]

    const result = await store.updateWorkOrderStatus('wo-1', {
      status: 'resolved',
      note: '已恢复运行',
    })

    expect(apiPost).toHaveBeenCalledWith('/work-orders/wo-1/status', {
      status: 'resolved',
      note: '已恢复运行',
    })
    expect(result.status).toBe('resolved')
    expect(store.workOrders[0].notes).toBe('已恢复运行')
  })

  it('updates note and reminder count after remind action', async () => {
    apiPost.mockResolvedValue({
      data: {
        id: 'wo-1',
        status: 'notified',
        notes: '超时未响应，重新催办',
        reminder_count: 1,
        last_reminded_at: '2026-05-08T12:00:00',
        timeline: [],
      },
    })

    const store = useWorkOrderStore()
    store.workOrders = [{ id: 'wo-1', status: 'notified', notes: '', reminder_count: 0, timeline: [] }]

    const result = await store.remindWorkOrder('wo-1', {
      note: '超时未响应，重新催办',
    })

    expect(apiPost).toHaveBeenCalledWith('/work-orders/wo-1/remind', {
      note: '超时未响应，重新催办',
    })
    expect(result.reminder_count).toBe(1)
    expect(store.workOrders[0].notes).toBe('超时未响应，重新催办')
    expect(store.workOrders[0].last_reminded_at).toBe('2026-05-08T12:00:00')
  })
  it('exposes quick filter summary counts for dashboard cards', () => {
    const store = useWorkOrderStore()
    store.workOrders = [
      { id: 'wo-1', is_overdue: true, message_status: 'failed', reminder_count: 2, assignee_id: 'a-1' },
      { id: 'wo-2', is_overdue: false, message_status: 'pending', reminder_count: 1, assignee_id: '' },
      { id: 'wo-3', is_overdue: false, message_status: 'success', reminder_count: 0, assignee_id: 'a-2' },
    ]

    expect(store.summary).toEqual({
      total: 3,
      overdueCount: 1,
      pushFailedCount: 1,
      remindedCount: 2,
      unassignedCount: 1,
    })
  })
})
