import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

const { apiGet } = vi.hoisted(() => ({
  apiGet: vi.fn(),
}))

vi.mock('../src/utils/api', () => ({
  apiClient: {
    get: apiGet,
  },
}))

import { useAssigneeStore } from '../src/stores/assignee'
import { useElevatorStore } from '../src/stores/elevator'
import { useWorkOrderStore } from '../src/stores/workOrder'

describe('list stores fail soft on read errors', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    apiGet.mockReset()
  })

  it('keeps the last work-order list when fetching work orders fails', async () => {
    const store = useWorkOrderStore()
    store.workOrders = [{ id: 'wo-1', status: 'pending' }]
    apiGet.mockRejectedValueOnce(new Error('database is locked'))

    const result = await store.fetchWorkOrders({ status: 'pending' })

    expect(apiGet).toHaveBeenCalledWith('/work-orders', {
      params: { status: 'pending' },
      timeout: 8000,
    })
    expect(result).toEqual([{ id: 'wo-1', status: 'pending' }])
    expect(store.workOrders).toEqual([{ id: 'wo-1', status: 'pending' }])
    expect(store.loading).toBe(false)
  })

  it('keeps the last assignee list when fetching assignees fails', async () => {
    const store = useAssigneeStore()
    store.assignees = [{ id: 'a-1', name: '值班员A' }]
    apiGet.mockRejectedValueOnce(new Error('request failed'))

    const result = await store.fetchAssignees()

    expect(apiGet).toHaveBeenCalledWith('/assignees')
    expect(result).toEqual([{ id: 'a-1', name: '值班员A' }])
    expect(store.assignees).toEqual([{ id: 'a-1', name: '值班员A' }])
    expect(store.loading).toBe(false)
  })

  it('keeps the last elevator list when fetching elevators fails', async () => {
    const store = useElevatorStore()
    store.elevators = [{ id: 'e-1', name: '测试电梯', is_online: false }]
    apiGet.mockRejectedValueOnce(new Error('request failed'))

    const result = await store.fetchElevators()

    expect(apiGet).toHaveBeenCalledWith('/elevators', {
      timeout: 8000,
    })
    expect(result).toEqual([{ id: 'e-1', name: '测试电梯', is_online: false }])
    expect(store.elevators).toEqual([{ id: 'e-1', name: '测试电梯', is_online: false }])
    expect(store.loading).toBe(false)
  })
})
