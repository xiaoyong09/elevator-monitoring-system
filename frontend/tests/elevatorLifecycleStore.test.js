import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

const { apiGet, apiPost, apiPut, apiDelete } = vi.hoisted(() => ({
  apiGet: vi.fn(),
  apiPost: vi.fn(),
  apiPut: vi.fn(),
  apiDelete: vi.fn(),
}))

vi.mock('../src/utils/api', () => ({
  apiClient: {
    get: apiGet,
    post: apiPost,
    put: apiPut,
    delete: apiDelete,
  },
}))

import { useElevatorLifecycleStore } from '../src/stores/elevatorLifecycle'

describe('useElevatorLifecycleStore', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    apiGet.mockReset()
    apiPost.mockReset()
    apiPut.mockReset()
    apiDelete.mockReset()
  })

  it('fetches overview with normalized filters', async () => {
    apiGet.mockResolvedValue({
      data: {
        summary: { total_elevators: 1, overdue_count: 1 },
        items: [{ elevator: { id: 'e-1' }, due_state: 'overdue' }],
        risk_queue: [{ event: { id: 'event-1' } }],
      },
    })

    const store = useElevatorLifecycleStore()
    const result = await store.fetchOverview({
      stage: 'maintenance',
      status: '',
      due_state: 'overdue',
      keyword: ' 北区 ',
    })

    expect(apiGet).toHaveBeenCalledWith('/elevator-lifecycle', {
      params: {
        stage: 'maintenance',
        due_state: 'overdue',
        keyword: '北区',
      },
    })
    expect(result.summary.overdue_count).toBe(1)
    expect(store.items).toHaveLength(1)
    expect(store.riskQueue).toHaveLength(1)
  })

  it('deduplicates identical in-flight overview requests', async () => {
    let resolveOverview
    apiGet.mockReturnValue(new Promise((resolve) => {
      resolveOverview = resolve
    }))

    const store = useElevatorLifecycleStore()
    const firstRequest = store.fetchOverview({ keyword: ' 北区 ' })
    const secondRequest = store.fetchOverview({ keyword: '北区' })

    expect(apiGet).toHaveBeenCalledTimes(1)

    resolveOverview({
      data: {
        summary: { total_elevators: 1 },
        items: [{ elevator: { id: 'e-1' } }],
        risk_queue: [],
      },
    })
    await Promise.all([firstRequest, secondRequest])

    expect(store.summary.total_elevators).toBe(1)
  })

  it('keeps stale overview responses from replacing newer filter results', async () => {
    let resolveMaintenance
    let resolveInspection
    apiGet
      .mockReturnValueOnce(new Promise((resolve) => {
        resolveMaintenance = resolve
      }))
      .mockReturnValueOnce(new Promise((resolve) => {
        resolveInspection = resolve
      }))

    const store = useElevatorLifecycleStore()
    const maintenanceRequest = store.fetchOverview({ stage: 'maintenance' })
    const inspectionRequest = store.fetchOverview({ stage: 'inspection' })

    expect(apiGet).toHaveBeenCalledTimes(2)

    resolveInspection({
      data: {
        summary: { total_elevators: 2 },
        items: [{ elevator: { id: 'inspection-elevator' }, current_stage: 'inspection' }],
        risk_queue: [],
      },
    })
    await inspectionRequest
    expect(store.items[0].elevator.id).toBe('inspection-elevator')

    resolveMaintenance({
      data: {
        summary: { total_elevators: 1 },
        items: [{ elevator: { id: 'maintenance-elevator' }, current_stage: 'maintenance' }],
        risk_queue: [],
      },
    })
    await maintenanceRequest

    expect(store.items[0].elevator.id).toBe('inspection-elevator')
    expect(store.summary.total_elevators).toBe(2)
  })

  it('deduplicates detail requests and ignores stale detail responses', async () => {
    let resolveFirstDetail
    let resolveSecondDetail
    apiGet
      .mockReturnValueOnce(new Promise((resolve) => {
        resolveFirstDetail = resolve
      }))
      .mockReturnValueOnce(new Promise((resolve) => {
        resolveSecondDetail = resolve
      }))

    const store = useElevatorLifecycleStore()
    const firstRequest = store.fetchDetail(' e-1 ')
    const duplicateFirstRequest = store.fetchDetail('e-1')

    expect(apiGet).toHaveBeenCalledTimes(1)

    const secondRequest = store.fetchDetail('e-2')
    expect(apiGet).toHaveBeenCalledTimes(2)
    expect(apiGet).toHaveBeenLastCalledWith('/elevator-lifecycle/e-2')

    resolveSecondDetail({
      data: {
        elevator: { id: 'e-2' },
        events: [{ id: 'event-2' }],
      },
    })
    await secondRequest
    expect(store.currentDetail.elevator.id).toBe('e-2')

    resolveFirstDetail({
      data: {
        elevator: { id: 'e-1' },
        events: [{ id: 'event-1' }],
      },
    })
    await firstRequest

    expect(store.currentDetail.elevator.id).toBe('e-2')
    expect(store.detailLoading).toBe(false)
  })

  it('loads detail and writes lifecycle events', async () => {
    apiGet.mockResolvedValueOnce({
      data: {
        elevator: { id: 'e-1' },
        events: [{ id: 'event-1', title: '年检' }],
      },
    })
    apiPost.mockResolvedValue({ data: { id: 'event-2' } })
    apiPut.mockResolvedValue({ data: { id: 'event-2', status: 'completed' } })
    apiDelete.mockResolvedValue({ data: { event_id: 'event-2' } })

    const store = useElevatorLifecycleStore()

    await expect(store.fetchDetail('e-1')).resolves.toMatchObject({
      elevator: { id: 'e-1' },
    })
    await expect(store.createEvent({ elevator_id: 'e-1', title: '维保' })).resolves.toMatchObject({ id: 'event-2' })
    await expect(store.updateEvent('event-2', { status: 'completed' })).resolves.toMatchObject({ status: 'completed' })
    await expect(store.deleteEvent('event-2')).resolves.toBe(true)

    expect(apiGet).toHaveBeenCalledWith('/elevator-lifecycle/e-1')
    expect(apiPost).toHaveBeenCalledWith('/elevator-lifecycle/events', { elevator_id: 'e-1', title: '维保' })
    expect(apiPut).toHaveBeenCalledWith('/elevator-lifecycle/events/event-2', { status: 'completed' })
    expect(apiDelete).toHaveBeenCalledWith('/elevator-lifecycle/events/event-2')
  })

  it('keeps backend error details visible', async () => {
    apiPost.mockRejectedValue({
      response: {
        data: {
          detail: 'elevator_not_found',
        },
      },
    })

    const store = useElevatorLifecycleStore()
    const result = await store.createEvent({ elevator_id: 'missing', title: '维保' })

    expect(result).toBeNull()
    expect(store.error).toBe('elevator_not_found')
  })
})
