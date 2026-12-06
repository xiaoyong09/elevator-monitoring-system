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

import { useElevatorStore } from '../src/stores/elevator'

describe('useElevatorStore diagnostics helpers', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    apiGet.mockReset()
    apiPost.mockReset()
    apiPut.mockReset()
    apiDelete.mockReset()
  })

  it('fetches and stores normalized diagnostics by elevator id', async () => {
    apiGet.mockResolvedValue({
      data: {
        elevator_id: 'e-1',
        elevator_name: '测试电梯',
        elevator_exists: true,
        monitor_present: true,
        is_running: false,
        is_connected: false,
        latest_frame_available: false,
        last_frame_at: null,
        last_error: 'rtsp_connect_failed',
        read_failures: 3,
        fps: 0,
        rtsp_url: 'rtsp://demo',
        summary: 'RTSP 连接失败',
        suggested_actions: [
          '确认 RTSP 地址、账号密码和通道号是否正确',
        ],
      },
    })

    const store = useElevatorStore()
    const diagnostics = await store.fetchMonitorDiagnostics('e-1')

    expect(apiGet).toHaveBeenCalledWith(
      '/elevators/e-1/diagnostics',
      { timeout: 8000 },
    )
    expect(diagnostics.summary).toBe('RTSP 连接失败')
    expect(diagnostics.lastError).toBe('rtsp_connect_failed')
    expect(store.getMonitorDiagnostics('e-1')).toEqual(diagnostics)
  })

  it('lets diagnostics batch refresh return while a slow stream diagnosis continues', async () => {
    vi.useFakeTimers()

    function buildDiagnosticsPayload(id) {
      return {
        elevator_id: id,
        elevator_name: id,
        elevator_exists: true,
        monitor_present: true,
        is_running: true,
        is_connected: true,
        latest_frame_available: true,
        last_frame_at: '2026-06-08T17:20:00',
        last_error: null,
        read_failures: 0,
        fps: 12,
        rtsp_url: `rtsp://${id}`,
        stream_state: 'streaming',
      }
    }

    let resolveSlow
    apiGet.mockImplementation((url) => {
      if (url.includes('/elevators/slow/diagnostics')) {
        return new Promise((resolve) => {
          resolveSlow = resolve
        })
      }
      return Promise.resolve({ data: buildDiagnosticsPayload('fast') })
    })

    try {
      const store = useElevatorStore()
      const batch = store.fetchMonitorDiagnosticsBatch(['slow', 'fast'], { waitTimeoutMs: 50 })

      await vi.advanceTimersByTimeAsync(50)

      await expect(batch).resolves.toEqual([])
      expect(apiGet).toHaveBeenCalledTimes(2)
      expect(store.getMonitorDiagnostics('fast')).toMatchObject({
        elevatorId: 'fast',
        streamState: 'streaming',
      })

      resolveSlow({ data: buildDiagnosticsPayload('slow') })
      await Promise.resolve()

      expect(store.getMonitorDiagnostics('slow')).toMatchObject({
        elevatorId: 'slow',
        streamState: 'streaming',
      })
    } finally {
      vi.useRealTimers()
    }
  })

  it('keeps silent status polling failures out of the global read error', async () => {
    apiGet
      .mockResolvedValueOnce({ data: [{ id: 'e-1', is_online: true }] })
      .mockRejectedValueOnce(new Error('status timeout'))

    const store = useElevatorStore()
    await store.fetchElevators()

    const result = await store.fetchElevatorStatus({ silent: true })

    expect(apiGet).toHaveBeenNthCalledWith(
      2,
      '/elevators/status',
      { timeout: 5000 },
    )
    expect(result).toEqual([{ id: 'e-1', is_online: true }])
    expect(store.error).toBeNull()
  })

  it('keeps backend update errors visible for config save failures', async () => {
    apiPut.mockRejectedValue({
      response: {
        data: {
          detail: '电梯不存在',
        },
      },
      message: 'Request failed with status code 404',
    })

    const store = useElevatorStore()
    const result = await store.updateElevator('missing-elevator', { config: {} })

    expect(result).toBeNull()
    expect(apiPut).toHaveBeenCalledWith('/elevators/missing-elevator', { config: {} })
    expect(store.error).toBe('电梯不存在')
  })
})
