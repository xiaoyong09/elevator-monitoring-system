import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('../utils/api', () => ({
  apiClient: {
    get: vi.fn(),
    post: vi.fn(),
  },
}))

import { apiClient as api } from '../utils/api'
import { useElevatorStore } from './elevator'

describe('elevator store diagnostics', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('uses a bounded timeout when refreshing monitor diagnostics', async () => {
    api.get.mockResolvedValue({
      data: {
        elevator_id: 'elevator-1',
        elevator_exists: true,
        summary: 'ok',
      },
    })

    const store = useElevatorStore()

    await store.fetchMonitorDiagnostics('elevator-1')

    expect(api.get).toHaveBeenCalledWith(
      '/elevators/elevator-1/diagnostics',
      { timeout: 8000 },
    )
  })

  it('uses a bounded timeout when refreshing the elevator list', async () => {
    api.get.mockResolvedValue({ data: [] })

    const store = useElevatorStore()

    await store.fetchElevators()

    expect(api.get).toHaveBeenCalledWith(
      '/elevators',
      { timeout: 8000 },
    )
  })

  it('reuses an in-flight elevator list request', async () => {
    let resolveRequest
    api.get.mockImplementationOnce(() => new Promise((resolve) => {
      resolveRequest = resolve
    }))

    const store = useElevatorStore()
    store.elevators = [{ id: 'cached-elevator', name: 'Cached Elevator', is_online: false }]

    const firstRequest = store.fetchElevators()
    const secondRequest = store.fetchElevators()

    expect(api.get).toHaveBeenCalledTimes(1)

    resolveRequest({
      data: [{ id: 'fresh-elevator', name: 'Fresh Elevator', is_online: true }],
    })

    await expect(firstRequest).resolves.toEqual([
      { id: 'fresh-elevator', name: 'Fresh Elevator', is_online: true },
    ])
    await expect(secondRequest).resolves.toEqual([
      { id: 'fresh-elevator', name: 'Fresh Elevator', is_online: true },
    ])

    expect(store.elevators).toEqual([
      { id: 'fresh-elevator', name: 'Fresh Elevator', is_online: true },
    ])
    expect(store.error).toBe(null)
    expect(store.loading).toBe(false)
  })

  it('reuses an in-flight diagnostics request for the same elevator', async () => {
    let resolveRequest
    api.get.mockImplementation(() => new Promise((resolve) => {
      resolveRequest = resolve
    }))

    const store = useElevatorStore()

    const firstRequest = store.fetchMonitorDiagnostics('elevator-1')
    const secondRequest = store.fetchMonitorDiagnostics('elevator-1')

    expect(api.get).toHaveBeenCalledTimes(1)

    resolveRequest({
      data: {
        elevator_id: 'elevator-1',
        elevator_exists: true,
        summary: 'ok',
      },
    })

    await expect(firstRequest).resolves.toMatchObject({ elevatorId: 'elevator-1' })
    await expect(secondRequest).resolves.toMatchObject({ elevatorId: 'elevator-1' })
  })

  it('syncs list online state from fresh diagnostics', async () => {
    api.get.mockResolvedValue({
      data: {
        elevator_id: 'elevator-1',
        elevator_exists: true,
        monitor_present: true,
        is_running: true,
        is_connected: true,
        latest_frame_available: true,
        effective_online: true,
        summary: '监控运行正常',
      },
    })

    const store = useElevatorStore()
    store.elevators = [
      { id: 'elevator-1', name: '1 号梯', is_online: false },
    ]

    await store.fetchMonitorDiagnostics('elevator-1')

    expect(store.elevators[0].is_online).toBe(true)
    expect(store.runningCount).toBe(1)
  })
})
