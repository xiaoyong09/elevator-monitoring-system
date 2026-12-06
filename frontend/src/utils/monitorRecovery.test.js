import { describe, expect, it, vi } from 'vitest'

import {
  createMonitorRecoveryRunner,
  shouldRefreshPreviewAfterRecovery,
} from './monitorRecovery'

describe('shouldRefreshPreviewAfterRecovery', () => {
  it('refreshes preview when a usable frame recovers after warmup', () => {
    const shouldRefresh = shouldRefreshPreviewAfterRecovery({
      isMonitoring: true,
      reason: 'diagnostics-update',
      previousDiagnostics: {
        latestFrameAvailable: false,
        streamState: 'waiting_for_frame',
      },
      nextDiagnostics: {
        latestFrameAvailable: true,
        streamState: 'streaming',
      },
    })

    expect(shouldRefresh).toBe(true)
  })

  it('refreshes preview on resume when monitoring is active and frames are usable', () => {
    const shouldRefresh = shouldRefreshPreviewAfterRecovery({
      isMonitoring: true,
      reason: 'visibility',
      nextDiagnostics: {
        latestFrameAvailable: true,
        streamState: 'streaming',
      },
    })

    expect(shouldRefresh).toBe(true)
  })

  it('allows forced preview refresh after image errors even before diagnostics recover', () => {
    const shouldRefresh = shouldRefreshPreviewAfterRecovery({
      isMonitoring: true,
      reason: 'preview-error',
      forcePreviewRefresh: true,
      nextDiagnostics: {
        latestFrameAvailable: false,
        streamState: 'reconnecting',
      },
    })

    expect(shouldRefresh).toBe(true)
  })

  it('does not refresh preview when monitoring is stopped', () => {
    const shouldRefresh = shouldRefreshPreviewAfterRecovery({
      isMonitoring: false,
      reason: 'visibility',
      nextDiagnostics: {
        latestFrameAvailable: true,
        streamState: 'streaming',
      },
    })

    expect(shouldRefresh).toBe(false)
  })
})

describe('createMonitorRecoveryRunner', () => {
  it('queues overlapping recovery requests and allows a new one after completion', async () => {
    let resolveRecovery
    const recoverFn = vi.fn()
      .mockImplementationOnce(() => new Promise((resolve) => {
        resolveRecovery = resolve
      }))
      .mockResolvedValueOnce('queued-recovered')
      .mockResolvedValueOnce('recovered-again')
    const runRecovery = createMonitorRecoveryRunner(recoverFn)

    const firstRun = runRecovery({ reason: 'visibility' })
    const secondRun = runRecovery({ reason: 'focus' })

    expect(recoverFn).toHaveBeenCalledTimes(1)
    expect(secondRun).not.toBe(firstRun)

    resolveRecovery('recovered')
    await expect(firstRun).resolves.toBe('recovered')
    await expect(secondRun).resolves.toBe('queued-recovered')

    const thirdRun = runRecovery({ reason: 'pageshow' })
    expect(recoverFn).toHaveBeenCalledTimes(3)
    await expect(thirdRun).resolves.toBe('recovered-again')
  })

  it('reruns recovery after the in-flight request settles when a later recovery is queued', async () => {
    let resolveFirstRun
    const recoverFn = vi.fn()
      .mockImplementationOnce(() => new Promise((resolve) => {
        resolveFirstRun = resolve
      }))
      .mockResolvedValueOnce('queued-result')
    const runRecovery = createMonitorRecoveryRunner(recoverFn)

    const firstRun = runRecovery({ reason: 'visibility' })
    const queuedRun = runRecovery({ reason: 'preview-error', forcePreviewRefresh: true })

    expect(recoverFn).toHaveBeenCalledTimes(1)

    resolveFirstRun('first-result')

    await expect(firstRun).resolves.toBe('first-result')
    await expect(queuedRun).resolves.toBe('queued-result')
    expect(recoverFn).toHaveBeenCalledTimes(2)
    expect(recoverFn).toHaveBeenNthCalledWith(2, {
      reason: 'preview-error',
      forcePreviewRefresh: true,
    })
  })

  it('merges queued recovery context and preserves forced preview refresh', async () => {
    let resolveFirstRun
    const recoverFn = vi.fn()
      .mockImplementationOnce(() => new Promise((resolve) => {
        resolveFirstRun = resolve
      }))
      .mockResolvedValueOnce('merged-result')
    const runRecovery = createMonitorRecoveryRunner(recoverFn)

    const firstRun = runRecovery({ reason: 'visibility' })
    const forcedQueuedRun = runRecovery({
      reason: 'preview-error',
      forcePreviewRefresh: true,
      diagnosticsOnly: true,
    })
    const mergedQueuedRun = runRecovery({ reason: 'focus' })

    expect(forcedQueuedRun).toBe(mergedQueuedRun)

    resolveFirstRun('first-result')

    await expect(firstRun).resolves.toBe('first-result')
    await expect(mergedQueuedRun).resolves.toBe('merged-result')
    expect(recoverFn).toHaveBeenCalledTimes(2)
    expect(recoverFn).toHaveBeenNthCalledWith(2, {
      reason: 'focus',
      forcePreviewRefresh: true,
      diagnosticsOnly: true,
    })
  })
})
