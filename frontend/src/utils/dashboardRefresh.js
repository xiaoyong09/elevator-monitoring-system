import { apiClient as api } from './api'
import {
  BACKEND_RECONNECT_INTERVAL_MS,
  getBackendConnectionSnapshot,
  getBackendConnectionState,
  isBackendReconnectError,
  markBackendAvailable,
  markBackendUnavailable,
  resetBackendConnectionState,
  shouldSkipBackendRefresh,
} from './backendConnection'

export const DASHBOARD_RECONNECT_INTERVAL_MS = BACKEND_RECONNECT_INTERVAL_MS
const DASHBOARD_BACKEND_PROBE_TIMEOUT_MS = 2500

export function useDashboardBackendConnection() {
  return getBackendConnectionState()
}

export { resetBackendConnectionState }

export async function probeDashboardBackend() {
  const { data } = await api.get('/system/health', {
    timeout: DASHBOARD_BACKEND_PROBE_TIMEOUT_MS,
  })
  return data
}

function buildBackendPausedResult(reason = 'backoff') {
  const state = getBackendConnectionSnapshot()
  return {
    ok: false,
    backendUnavailable: true,
    paused: true,
    reason,
    failures: [
      {
        name: 'backend-connection',
        message: state.message || '后端重连中，实时刷新已暂停',
      },
    ],
  }
}

async function ensureBackendReady({
  backendProbe,
  forceProbe = false,
  now = Date.now(),
} = {}) {
  if (!backendProbe) {
    return null
  }

  if (!forceProbe && shouldSkipBackendRefresh(now)) {
    return buildBackendPausedResult()
  }

  try {
    await backendProbe()
    markBackendAvailable({ forceRecoveredAt: true })
    return null
  } catch (error) {
    markBackendUnavailable(error, {
      now,
      message: isBackendReconnectError(error)
        ? undefined
        : '后端健康检查未通过，实时刷新已暂停',
    })
    return buildBackendPausedResult('probe-failed')
  }
}

function buildTaskFailure(result, task) {
  return {
    name: task.name,
    message: result.reason?.message || String(result.reason || 'refresh failed'),
    reason: result.reason,
  }
}

function getBackendUnavailableResult(failures) {
  const state = getBackendConnectionSnapshot()
  return {
    ok: false,
    backendUnavailable: true,
    paused: true,
    reason: 'backend-unavailable',
    failures: failures.length
      ? failures
      : [
          {
            name: 'backend-connection',
            message: state.message || '后端重连中，实时刷新已暂停',
          },
        ],
  }
}

export async function refreshDashboardLiveData({
  elevatorStore,
  alarmStore,
  workOrderStore,
  bumpSnapshotTick,
  preloadDiagnostics,
  fullRefresh = false,
  includeDiagnostics = false,
  useBackendProbe = false,
  backendProbe = null,
  forceProbe = false,
  now = Date.now(),
}) {
  const effectiveBackendProbe = backendProbe || (useBackendProbe ? probeDashboardBackend : null)
  const backendGate = await ensureBackendReady({
    backendProbe: effectiveBackendProbe,
    forceProbe,
    now,
  })

  if (backendGate) {
    return backendGate
  }

  const tasks = [
    {
      name: fullRefresh ? 'elevators' : 'elevator-status',
      run: () => fullRefresh && elevatorStore?.fetchElevators
        ? elevatorStore.fetchElevators()
        : elevatorStore.fetchElevatorStatus({ silent: true }),
    },
    {
      name: 'alarms',
      run: () => alarmStore.fetchAlarms(),
    },
  ]

  if (workOrderStore?.fetchWorkOrders) {
    tasks.push({
      name: 'work-orders',
      run: () => workOrderStore.fetchWorkOrders(),
    })
  }

  const results = await Promise.allSettled(
    tasks.map((task) => Promise.resolve().then(task.run)),
  )
  const failures = results
    .map((result, index) => ({ result, task: tasks[index] }))
    .filter(({ result }) => result.status === 'rejected')
    .map(({ result, task }) => buildTaskFailure(result, task))

  const backendFailure = failures.find((failure) => isBackendReconnectError(failure.reason))
  if (backendFailure) {
    markBackendUnavailable(backendFailure.reason)
  }

  if (getBackendConnectionSnapshot().reconnecting) {
    return getBackendUnavailableResult(failures)
  }

  if (includeDiagnostics && preloadDiagnostics) {
    try {
      await preloadDiagnostics()
    } catch (error) {
      const failure = {
        name: 'diagnostics',
        message: error?.message || String(error || 'refresh failed'),
        reason: error,
      }
      failures.push(failure)

      if (isBackendReconnectError(error)) {
        markBackendUnavailable(error)
        return getBackendUnavailableResult(failures)
      }
    }
  }

  bumpSnapshotTick()

  return {
    ok: failures.length === 0,
    failures,
  }
}

export function createDashboardPoller(refreshFn) {
  let inFlightPromise = null

  return function pollDashboard(...args) {
    if (inFlightPromise) {
      return inFlightPromise
    }

    inFlightPromise = Promise.resolve(refreshFn(...args))
      .finally(() => {
        inFlightPromise = null
      })

    return inFlightPromise
  }
}
