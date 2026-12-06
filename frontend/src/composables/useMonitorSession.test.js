import { describe, expect, it, vi } from 'vitest'
import { createMonitorSessionController } from './useMonitorSession'

class FakeSocket {
  constructor(url) {
    this.url = url
    this.sent = []
    this.closed = false
    FakeSocket.instances.push(this)
  }

  send(payload) {
    this.sent.push(payload)
  }

  close() {
    this.closed = true
  }
}

FakeSocket.instances = []

describe('createMonitorSessionController', () => {
  it('subscribes and forwards stats messages', () => {
    FakeSocket.instances = []
    const onStats = vi.fn()
    const controller = createMonitorSessionController({
      isMonitoring: () => true,
      elevatorId: () => 'elevator-1',
      createSocket: (url) => new FakeSocket(url),
      buildUrl: (path) => `ws://local${path}`,
      onStats,
      recover: vi.fn(),
      visibilityState: () => 'visible',
      setTimeoutFn: vi.fn(),
      clearTimeoutFn: vi.fn(),
    })

    controller.connect()
    FakeSocket.instances[0].onopen()
    FakeSocket.instances[0].onmessage({
      data: JSON.stringify({ type: 'stats', data: { state: { fps: 12 } } }),
    })

    expect(FakeSocket.instances[0].url).toBe('ws://local/ws/monitor/elevator-1')
    expect(FakeSocket.instances[0].sent).toEqual([JSON.stringify({ type: 'subscribe' })])
    expect(onStats).toHaveBeenCalledWith({ state: { fps: 12 } })
  })

  it('schedules recovery after websocket close while visible', () => {
    FakeSocket.instances = []
    const recover = vi.fn()
    const setTimeoutFn = vi.fn((fn) => {
      fn()
      return 1
    })
    const controller = createMonitorSessionController({
      isMonitoring: () => true,
      elevatorId: () => 'elevator-1',
      createSocket: (url) => new FakeSocket(url),
      buildUrl: (path) => `ws://local${path}`,
      onStats: vi.fn(),
      recover,
      visibilityState: () => 'visible',
      setTimeoutFn,
      clearTimeoutFn: vi.fn(),
    })

    controller.connect()
    FakeSocket.instances[0].onclose()

    expect(setTimeoutFn).toHaveBeenCalled()
    expect(recover).toHaveBeenCalledWith({ reason: 'ws-close' })
  })
})
