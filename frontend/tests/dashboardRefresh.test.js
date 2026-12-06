import { beforeEach, describe, expect, it, vi } from 'vitest'

import {
  createDashboardPoller,
  refreshDashboardLiveData,
  resetBackendConnectionState,
} from '../src/utils/dashboardRefresh'

describe('dashboard refresh helpers', () => {
  beforeEach(() => {
    resetBackendConnectionState()
  })

  it('refreshes lightweight dashboard data without preloading diagnostics', async () => {
    const calls = []
    const elevatorStore = {
      fetchElevatorStatus: vi.fn(async (options) => {
        calls.push(['status', options])
      }),
    }
    const alarmStore = {
      fetchAlarms: vi.fn(async () => {
        calls.push(['alarms'])
      }),
    }
    const workOrderStore = {
      fetchWorkOrders: vi.fn(async () => {
        calls.push(['work-orders'])
      }),
    }
    const preloadDiagnostics = vi.fn(async () => {
      calls.push(['diagnostics'])
    })
    const bumpSnapshotTick = vi.fn(() => {
      calls.push(['snapshot'])
    })

    await refreshDashboardLiveData({
      elevatorStore,
      alarmStore,
      workOrderStore,
      preloadDiagnostics,
      bumpSnapshotTick,
    })

    expect(elevatorStore.fetchElevatorStatus).toHaveBeenCalledWith({ silent: true })
    expect(elevatorStore.fetchElevatorStatus).toHaveBeenCalledTimes(1)
    expect(alarmStore.fetchAlarms).toHaveBeenCalledTimes(1)
    expect(workOrderStore.fetchWorkOrders).toHaveBeenCalledTimes(1)
    expect(preloadDiagnostics).not.toHaveBeenCalled()
    expect(bumpSnapshotTick).toHaveBeenCalledTimes(1)
    expect(calls).toEqual([
      ['status', { silent: true }],
      ['alarms'],
      ['work-orders'],
      ['snapshot'],
    ])
  })

  it('can refresh without a work order store', async () => {
    const calls = []
    const elevatorStore = {
      fetchElevatorStatus: vi.fn(async () => {
        calls.push('status')
      }),
    }
    const alarmStore = {
      fetchAlarms: vi.fn(async () => {
        calls.push('alarms')
      }),
    }
    const bumpSnapshotTick = vi.fn(() => {
      calls.push('snapshot')
    })

    await refreshDashboardLiveData({
      elevatorStore,
      alarmStore,
      bumpSnapshotTick,
    })

    expect(elevatorStore.fetchElevatorStatus).toHaveBeenCalledTimes(1)
    expect(alarmStore.fetchAlarms).toHaveBeenCalledTimes(1)
    expect(bumpSnapshotTick).toHaveBeenCalledTimes(1)
    expect(calls).toEqual(['status', 'alarms', 'snapshot'])
  })

  it('deduplicates overlapping poll requests and allows the next poll after completion', async () => {
    let resolveRefresh
    const refreshFn = vi.fn()
      .mockImplementationOnce(() => new Promise((resolve) => {
        resolveRefresh = resolve
      }))
      .mockResolvedValueOnce('done-again')
    const poll = createDashboardPoller(refreshFn)

    const firstRun = poll()
    const secondRun = poll()

    expect(refreshFn).toHaveBeenCalledTimes(1)
    expect(secondRun).toBe(firstRun)

    resolveRefresh('done')
    await firstRun

    const thirdRun = poll()
    expect(refreshFn).toHaveBeenCalledTimes(2)
    await expect(thirdRun).resolves.toBe('done-again')
  })

  it('keeps later dashboard refresh tasks running when one API call fails', async () => {
    const elevatorStore = {
      fetchElevatorStatus: vi.fn(async () => {
        throw new Error('status timeout')
      }),
    }
    const alarmStore = {
      fetchAlarms: vi.fn(async () => ['alarms']),
    }
    const workOrderStore = {
      fetchWorkOrders: vi.fn(async () => ['work-orders']),
    }
    const bumpSnapshotTick = vi.fn()

    const result = await refreshDashboardLiveData({
      elevatorStore,
      alarmStore,
      workOrderStore,
      bumpSnapshotTick,
    })

    expect(result.ok).toBe(false)
    expect(result.failures).toHaveLength(1)
    expect(alarmStore.fetchAlarms).toHaveBeenCalledTimes(1)
    expect(workOrderStore.fetchWorkOrders).toHaveBeenCalledTimes(1)
    expect(bumpSnapshotTick).toHaveBeenCalledTimes(1)
  })

  it('pauses dashboard data refresh when the backend probe is unavailable', async () => {
    const backendProbe = vi.fn(async () => {
      const error = new Error('connect ECONNREFUSED 127.0.0.1:8000')
      error.isAxiosError = true
      throw error
    })
    const elevatorStore = {
      fetchElevatorStatus: vi.fn(),
      fetchElevators: vi.fn(),
    }
    const alarmStore = {
      fetchAlarms: vi.fn(),
    }
    const workOrderStore = {
      fetchWorkOrders: vi.fn(),
    }
    const preloadDiagnostics = vi.fn()
    const bumpSnapshotTick = vi.fn()

    const result = await refreshDashboardLiveData({
      elevatorStore,
      alarmStore,
      workOrderStore,
      preloadDiagnostics,
      bumpSnapshotTick,
      backendProbe,
      now: 1000,
    })

    expect(result.backendUnavailable).toBe(true)
    expect(result.paused).toBe(true)
    expect(result.failures[0].name).toBe('backend-connection')
    expect(elevatorStore.fetchElevatorStatus).not.toHaveBeenCalled()
    expect(elevatorStore.fetchElevators).not.toHaveBeenCalled()
    expect(alarmStore.fetchAlarms).not.toHaveBeenCalled()
    expect(workOrderStore.fetchWorkOrders).not.toHaveBeenCalled()
    expect(preloadDiagnostics).not.toHaveBeenCalled()
    expect(bumpSnapshotTick).not.toHaveBeenCalled()
  })

  it('skips repeated probes during the backend reconnect backoff window', async () => {
    const firstProbe = vi.fn(async () => {
      const error = new Error('read ECONNRESET')
      error.isAxiosError = true
      throw error
    })
    const secondProbe = vi.fn()
    const elevatorStore = {
      fetchElevatorStatus: vi.fn(),
    }
    const alarmStore = {
      fetchAlarms: vi.fn(),
    }
    const bumpSnapshotTick = vi.fn()

    await refreshDashboardLiveData({
      elevatorStore,
      alarmStore,
      bumpSnapshotTick,
      backendProbe: firstProbe,
      now: 1000,
    })

    const result = await refreshDashboardLiveData({
      elevatorStore,
      alarmStore,
      bumpSnapshotTick,
      backendProbe: secondProbe,
      now: 2000,
    })

    expect(result.backendUnavailable).toBe(true)
    expect(result.reason).toBe('backoff')
    expect(secondProbe).not.toHaveBeenCalled()
    expect(elevatorStore.fetchElevatorStatus).not.toHaveBeenCalled()
    expect(alarmStore.fetchAlarms).not.toHaveBeenCalled()
    expect(bumpSnapshotTick).not.toHaveBeenCalled()
  })

  it('runs full dashboard refresh after a successful forced reconnect probe', async () => {
    const failedProbe = vi.fn(async () => {
      const error = new Error('connect ECONNREFUSED 127.0.0.1:8000')
      error.isAxiosError = true
      throw error
    })
    const recoveredProbe = vi.fn(async () => ({ status: 'running' }))
    const calls = []
    const elevatorStore = {
      fetchElevatorStatus: vi.fn(async () => {
        calls.push('status')
      }),
      fetchElevators: vi.fn(async () => {
        calls.push('elevators')
      }),
    }
    const alarmStore = {
      fetchAlarms: vi.fn(async () => {
        calls.push('alarms')
      }),
    }
    const workOrderStore = {
      fetchWorkOrders: vi.fn(async () => {
        calls.push('work-orders')
      }),
    }
    const preloadDiagnostics = vi.fn(async () => {
      calls.push('diagnostics')
    })
    const bumpSnapshotTick = vi.fn(() => {
      calls.push('snapshot')
    })

    await refreshDashboardLiveData({
      elevatorStore,
      alarmStore,
      workOrderStore,
      bumpSnapshotTick,
      backendProbe: failedProbe,
      now: 1000,
    })

    const result = await refreshDashboardLiveData({
      elevatorStore,
      alarmStore,
      workOrderStore,
      preloadDiagnostics,
      bumpSnapshotTick,
      backendProbe: recoveredProbe,
      fullRefresh: true,
      includeDiagnostics: true,
      forceProbe: true,
      now: 2000,
    })

    expect(result.ok).toBe(true)
    expect(elevatorStore.fetchElevators).toHaveBeenCalledTimes(1)
    expect(elevatorStore.fetchElevatorStatus).not.toHaveBeenCalled()
    expect(preloadDiagnostics).toHaveBeenCalledTimes(1)
    expect(calls).toEqual(['elevators', 'alarms', 'work-orders', 'diagnostics', 'snapshot'])
  })
})
