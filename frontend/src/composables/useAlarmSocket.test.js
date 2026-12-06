import { describe, expect, it, vi } from 'vitest'
import { createAlarmSocketController } from './useAlarmSocket'

class FakeSocket {
  constructor(url) {
    this.url = url
    this.closed = false
    this.sent = []
    FakeSocket.instances.push(this)
  }

  send(data) {
    this.sent.push(data)
  }

  close() {
    this.closed = true
  }
}

FakeSocket.instances = []

describe('createAlarmSocketController', () => {
  it('backs off repeated failed upgrades up to thirty seconds', () => {
    FakeSocket.instances = []
    const tasks = []
    const timer = vi.fn((callback) => { tasks.push(callback); return tasks.length })
    const controller = createAlarmSocketController({
      createSocket: (url) => new FakeSocket(url), buildUrl: (path) => path,
      onAlarm: vi.fn(), setTimeoutFn: timer, clearTimeoutFn: vi.fn(),
    })
    controller.connect()
    for (let attempt = 0; attempt < 6; attempt += 1) {
      FakeSocket.instances.at(-1).onclose()
      tasks.at(-1)()
    }
    expect(timer.mock.calls.map((call) => call[1])).toEqual([3000, 6000, 12000, 24000, 30000, 30000])
    controller.disconnect()
  })

  it('closes an unresponsive open socket when a heartbeat is unanswered', () => {
    FakeSocket.instances = []
    let heartbeat
    const controller = createAlarmSocketController({
      createSocket: (url) => new FakeSocket(url), buildUrl: (path) => path,
      onAlarm: vi.fn(), setIntervalFn: (callback) => { heartbeat = callback; return 1 },
      clearIntervalFn: vi.fn(),
    })
    controller.connect()
    FakeSocket.instances[0].onopen()
    heartbeat()
    FakeSocket.instances[0].onmessage({ data: 'pong' })
    heartbeat()
    expect(FakeSocket.instances[0].closed).toBe(false)
    heartbeat()
    expect(FakeSocket.instances[0].closed).toBe(true)
    controller.disconnect()
  })
  it('opens the alarm websocket and forwards new alarm events', () => {
    FakeSocket.instances = []
    const onAlarm = vi.fn()
    const controller = createAlarmSocketController({
      createSocket: (url) => new FakeSocket(url),
      buildUrl: (path) => `ws://local${path}`,
      onAlarm,
      setTimeoutFn: vi.fn(),
      clearTimeoutFn: vi.fn(),
    })

    controller.connect()
    FakeSocket.instances[0].onmessage({
      data: JSON.stringify({ type: 'new_alarm', data: { id: 'alarm-1' } }),
    })

    expect(FakeSocket.instances[0].url).toBe('ws://local/ws/alarms')
    expect(onAlarm).toHaveBeenCalledWith({ id: 'alarm-1' })
  })

  it('does not reconnect after an intentional disconnect', () => {
    FakeSocket.instances = []
    const setTimeoutFn = vi.fn()
    const controller = createAlarmSocketController({
      createSocket: (url) => new FakeSocket(url),
      buildUrl: (path) => `ws://local${path}`,
      onAlarm: vi.fn(),
      setTimeoutFn,
      clearTimeoutFn: vi.fn(),
    })

    controller.connect()
    const onClose = FakeSocket.instances[0].onclose
    controller.disconnect()
    onClose()

    expect(FakeSocket.instances[0].closed).toBe(true)
    expect(setTimeoutFn).not.toHaveBeenCalled()
  })

  it('reports lifecycle states for the realtime link indicator', () => {
    FakeSocket.instances = []
    let reconnectTask
    const statuses = []
    const setTimeoutFn = vi.fn((callback) => {
      reconnectTask = callback
      return 100
    })
    const clearTimeoutFn = vi.fn()
    const controller = createAlarmSocketController({
      createSocket: (url) => new FakeSocket(url),
      buildUrl: (path) => `ws://local${path}`,
      onAlarm: vi.fn(),
      onStatus: (status) => statuses.push(status),
      setTimeoutFn,
      clearTimeoutFn,
    })

    controller.connect()
    expect(statuses).toEqual(['connecting'])

    FakeSocket.instances[0].onopen()
    expect(statuses).toEqual(['connecting', 'open'])

    FakeSocket.instances[0].onclose()
    expect(statuses).toEqual(['connecting', 'open', 'reconnecting'])
    expect(setTimeoutFn).toHaveBeenCalledTimes(1)

    reconnectTask()
    expect(FakeSocket.instances).toHaveLength(2)
    expect(statuses).toEqual(['connecting', 'open', 'reconnecting', 'connecting'])

    controller.disconnect()
    expect(statuses.at(-1)).toBe('closed')
    expect(clearTimeoutFn).toHaveBeenCalledWith(100)
  })

  it('keeps the socket alive and reports invalid realtime messages', () => {
    FakeSocket.instances = []
    const statuses = []
    const onAlarm = vi.fn()
    const controller = createAlarmSocketController({
      createSocket: (url) => new FakeSocket(url),
      buildUrl: (path) => `ws://local${path}`,
      onAlarm,
      onStatus: (status) => statuses.push(status),
      setTimeoutFn: vi.fn(),
      clearTimeoutFn: vi.fn(),
    })

    controller.connect()

    expect(() => {
      FakeSocket.instances[0].onmessage({ data: '{invalid-json' })
    }).not.toThrow()

    expect(onAlarm).not.toHaveBeenCalled()
    expect(statuses).toEqual(['connecting', 'message_error'])
    expect(FakeSocket.instances[0].closed).toBe(false)
  })

  it('ignores websocket heartbeat pong messages', () => {
    FakeSocket.instances = []
    const statuses = []
    const onAlarm = vi.fn()
    const controller = createAlarmSocketController({
      createSocket: (url) => new FakeSocket(url),
      buildUrl: (path) => `ws://local${path}`,
      onAlarm,
      onStatus: (status) => statuses.push(status),
      setTimeoutFn: vi.fn(),
      clearTimeoutFn: vi.fn(),
    })

    controller.connect()
    FakeSocket.instances[0].onmessage({ data: 'pong' })

    expect(onAlarm).not.toHaveBeenCalled()
    expect(statuses).toEqual(['connecting'])
  })

  it('keeps websocket errors local and reconnects without marking the backend unavailable', () => {
    FakeSocket.instances = []
    const statuses = []
    const setTimeoutFn = vi.fn(() => 200)
    const markBackendUnavailableFn = vi.fn()
    const markBackendAvailableFn = vi.fn()
    const controller = createAlarmSocketController({
      createSocket: (url) => new FakeSocket(url),
      buildUrl: (path) => `ws://local${path}`,
      onAlarm: vi.fn(),
      onStatus: (status) => statuses.push(status),
      reconnectDelay: 3000,
      setTimeoutFn,
      clearTimeoutFn: vi.fn(),
      getBackendReconnectDelayMsFn: () => 0,
      markBackendUnavailableFn,
      markBackendAvailableFn,
    })

    controller.connect()
    FakeSocket.instances[0].onerror()
    FakeSocket.instances[0].onclose()

    expect(markBackendUnavailableFn).not.toHaveBeenCalled()
    expect(statuses).toEqual(['connecting', 'error', 'reconnecting'])
    expect(setTimeoutFn).toHaveBeenCalledWith(expect.any(Function), 3000)

    controller.disconnect()
  })

  it('keeps websocket open local without marking the backend available', () => {
    FakeSocket.instances = []
    const markBackendAvailableFn = vi.fn()
    const controller = createAlarmSocketController({
      createSocket: (url) => new FakeSocket(url),
      buildUrl: (path) => `ws://local${path}`,
      onAlarm: vi.fn(),
      setTimeoutFn: vi.fn(),
      clearTimeoutFn: vi.fn(),
      markBackendAvailableFn,
      markBackendUnavailableFn: vi.fn(),
    })

    controller.connect()
    FakeSocket.instances[0].onopen()

    expect(markBackendAvailableFn).not.toHaveBeenCalled()
  })

  it('keeps the alarm websocket alive with ping and clears heartbeat on disconnect', () => {
    FakeSocket.instances = []
    let heartbeatTask
    const setIntervalFn = vi.fn((callback) => {
      heartbeatTask = callback
      return 300
    })
    const clearIntervalFn = vi.fn()
    const controller = createAlarmSocketController({
      createSocket: (url) => new FakeSocket(url),
      buildUrl: (path) => `ws://local${path}`,
      onAlarm: vi.fn(),
      setTimeoutFn: vi.fn(),
      clearTimeoutFn: vi.fn(),
      setIntervalFn,
      clearIntervalFn,
      heartbeatInterval: 15000,
    })

    controller.connect()
    FakeSocket.instances[0].onopen()
    heartbeatTask()

    expect(setIntervalFn).toHaveBeenCalledWith(expect.any(Function), 15000)
    expect(FakeSocket.instances[0].sent).toEqual(['ping'])

    controller.disconnect()
    heartbeatTask()

    expect(clearIntervalFn).toHaveBeenCalledWith(300)
    expect(FakeSocket.instances[0].sent).toEqual(['ping'])
  })

  it('ignores stale reconnect timers after a newer socket is already active', () => {
    FakeSocket.instances = []
    const reconnectTasks = []
    const statuses = []
    const setTimeoutFn = vi.fn((callback) => {
      reconnectTasks.push(callback)
      return reconnectTasks.length
    })
    const controller = createAlarmSocketController({
      createSocket: (url) => new FakeSocket(url),
      buildUrl: (path) => `ws://local${path}`,
      onAlarm: vi.fn(),
      onStatus: (status) => statuses.push(status),
      reconnectDelay: 3000,
      setTimeoutFn,
      clearTimeoutFn: vi.fn(),
    })

    controller.connect()
    FakeSocket.instances[0].onclose()
    controller.connect()
    FakeSocket.instances[1].onopen()
    reconnectTasks[0]()

    expect(FakeSocket.instances).toHaveLength(2)
    expect(FakeSocket.instances[1].closed).toBe(false)
    expect(statuses).toEqual([
      'connecting',
      'reconnecting',
      'connecting',
      'open',
    ])

    controller.disconnect()
  })
})
