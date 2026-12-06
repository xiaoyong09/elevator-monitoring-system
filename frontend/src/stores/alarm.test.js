import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('../utils/api', () => ({
  apiClient: {
    get: vi.fn(),
    post: vi.fn(),
  },
}))

import { apiClient as api } from '../utils/api'
import { useAlarmStore } from './alarm'

describe('alarm store list refresh', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('uses a bounded timeout when refreshing the alarm list', async () => {
    api.get.mockResolvedValue({ data: [] })

    const store = useAlarmStore()

    await store.fetchAlarms({ status: 'handling' })

    expect(api.get).toHaveBeenCalledWith('/alarms', {
      params: { status: 'handling' },
      timeout: 8000,
    })
  })

  it('keeps cached alarms and records the list error when refresh times out', async () => {
    api.get.mockRejectedValue(new Error('timeout of 8000ms exceeded'))

    const store = useAlarmStore()
    store.alarms = [{ id: 'cached-alarm', status: 'handling' }]

    await expect(store.fetchAlarms()).resolves.toEqual([
      { id: 'cached-alarm', status: 'handling' },
    ])

    expect(store.alarms).toEqual([{ id: 'cached-alarm', status: 'handling' }])
    expect(store.listError).toBe('timeout of 8000ms exceeded')
    expect(store.loading).toBe(false)
  })

  it('ignores stale alarm list failures after a newer refresh succeeds', async () => {
    let rejectFirstRequest
    api.get
      .mockImplementationOnce(() => new Promise((resolve, reject) => {
        rejectFirstRequest = reject
      }))
      .mockResolvedValueOnce({
        data: [{ id: 'fresh-alarm', status: 'resolved' }],
      })

    const store = useAlarmStore()
    store.alarms = [{ id: 'cached-alarm', status: 'handling' }]

    const firstRequest = store.fetchAlarms()
    const secondRequest = store.fetchAlarms()

    await expect(secondRequest).resolves.toEqual([
      { id: 'fresh-alarm', status: 'resolved' },
    ])

    rejectFirstRequest(new Error('timeout of 8000ms exceeded'))
    await expect(firstRequest).resolves.toEqual([
      { id: 'fresh-alarm', status: 'resolved' },
    ])

    expect(store.alarms).toEqual([{ id: 'fresh-alarm', status: 'resolved' }])
    expect(store.listError).toBe(null)
    expect(store.loading).toBe(false)
  })
})
