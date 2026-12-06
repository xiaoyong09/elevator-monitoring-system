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

import { useAlarmStore } from '../src/stores/alarm'

describe('useAlarmStore action flows', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    apiGet.mockReset()
    apiPost.mockReset()
  })

  it('persists handler and note when starting to handle an alarm', async () => {
    apiPost.mockResolvedValue({ data: { message: 'ok' } })

    const store = useAlarmStore()
    store.alarms = [
      {
        id: 'alarm-1',
        status: 'pending',
        handler: '',
        handle_note: '',
      },
    ]

    const result = await store.startHandle('alarm-1', '值班员A', '已电话联系物业')

    expect(result).toBe(true)
    expect(apiPost).toHaveBeenCalledWith('/alarms/alarm-1/start-handle', {
      handler: '值班员A',
      note: '已电话联系物业',
    }, { timeout: 15000 })
    expect(store.alarms[0].status).toBe('handling')
    expect(store.alarms[0].handler).toBe('值班员A')
    expect(store.alarms[0].handle_note).toBe('已电话联系物业')
  })
})
