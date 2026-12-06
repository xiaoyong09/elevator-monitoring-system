import { describe, expect, it, vi } from 'vitest'

import {
  buildDashboardSnapshotUrl,
  buildElevatorLivePreviewUrl,
  buildElevatorSnapshotUrl,
  createSnapshotBackoffController,
  hasUsableSnapshotFrame,
  shouldRequestSnapshotImage,
} from '../src/utils/dashboardSnapshot'

describe('dashboard snapshot helpers', () => {
  it('builds small stale-tolerant thumbnail urls for dashboard cards', () => {
    const url = buildDashboardSnapshotUrl('elevator/1', {
      baseApiUrl: 'http://local/api',
      token: 123,
    })

    expect(url).toBe(
      'http://local/api/elevators/elevator%2F1/snapshot?include_stale=true&max_width=480&quality=65&t=123',
    )
  })

  it('builds stale-tolerant snapshot urls for operator preview surfaces', () => {
    const url = buildElevatorSnapshotUrl('elevator/1', {
      baseApiUrl: 'http://local/api',
      token: 456,
    })

    expect(url).toBe(
      'http://local/api/elevators/elevator%2F1/snapshot?include_stale=true&t=456',
    )
  })

  it('builds high-fps live preview urls for the detail page', () => {
    const url = buildElevatorLivePreviewUrl('elevator/1', {
      baseApiUrl: 'http://local/api',
      token: 789,
      targetFps: 45,
      maxWidth: 1280,
      quality: 70,
    })

    expect(url).toBe(
      'http://local/api/elevators/elevator%2F1/live.mjpg?target_fps=45&max_width=1280&quality=70&t=789',
    )
  })

  it('can leave live preview cadence to backend configuration', () => {
    const url = buildElevatorLivePreviewUrl('elevator/1', {
      baseApiUrl: 'http://local/api',
      token: 790,
    })

    expect(url).toBe('http://local/api/elevators/elevator%2F1/live.mjpg?t=790')
  })

  it('backs off failed snapshot images so dashboard refresh cannot loop on 404s', () => {
    let now = 1_000
    const controller = createSnapshotBackoffController({
      now: () => now,
      cooldownMs: 30_000,
    })

    expect(controller.shouldShowSnapshot('elevator-1')).toBe(true)

    controller.recordSnapshotError('elevator-1')

    expect(controller.shouldShowSnapshot('elevator-1')).toBe(false)

    now += 30_001

    expect(controller.shouldShowSnapshot('elevator-1')).toBe(true)
  })

  it('clears snapshot backoff after a successful image load', () => {
    const controller = createSnapshotBackoffController({
      now: () => 1_000,
      cooldownMs: 30_000,
    })

    controller.recordSnapshotError('elevator-1')
    controller.recordSnapshotLoad('elevator-1')

    expect(controller.shouldShowSnapshot('elevator-1')).toBe(true)
  })

  it('blocks snapshot image requests until diagnostics report a usable frame', () => {
    const controller = {
      shouldShowSnapshot: vi.fn(() => true),
    }

    expect(hasUsableSnapshotFrame({ latestFrameAvailable: false })).toBe(false)
    expect(shouldRequestSnapshotImage('elevator-1', { latestFrameAvailable: false }, controller)).toBe(false)
    expect(controller.shouldShowSnapshot).not.toHaveBeenCalled()

    expect(hasUsableSnapshotFrame({ latest_frame_available: true })).toBe(true)
    expect(shouldRequestSnapshotImage('elevator-1', { latest_frame_available: true }, controller)).toBe(true)
    expect(controller.shouldShowSnapshot).toHaveBeenCalledWith('elevator-1')
  })
})
