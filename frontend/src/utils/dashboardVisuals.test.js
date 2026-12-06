import { describe, expect, it } from 'vitest'

import { buildDashboardVisualMetrics } from './dashboardVisuals'

describe('buildDashboardVisualMetrics', () => {
  it('keeps device access diagnostics-aware for offline field debugging', () => {
    const metrics = buildDashboardVisualMetrics({
      elevators: [
        {
          id: 'E-1',
          name: '1号梯',
          is_online: false,
          rtsp_url: 'ezopen://camera/live',
        },
        {
          id: 'E-2',
          name: '2号梯',
          is_online: true,
          rtsp_url: 'rtsp://camera/live',
        },
      ],
      monitorDiagnosticsMap: {
        'E-1': {
          isRunning: true,
          isConnected: false,
          latestFrameAvailable: false,
          streamRuntimeSupport: false,
          lastError: 'video stream open failed',
        },
        'E-2': {
          isRunning: true,
          isConnected: true,
          latestFrameAvailable: true,
          streamRuntimeSupport: true,
          lastError: '',
        },
      },
    })

    expect(metrics.deviceAccess.running).toBe(1)
    expect(metrics.deviceAccess.diagnosticsReady).toBe(2)
    expect(metrics.deviceAccess.connected).toBe(1)
    expect(metrics.deviceAccess.latestFrameAvailable).toBe(1)
    expect(metrics.deviceAccess.stateMismatch).toBe(1)
    expect(metrics.deviceAccess.unsupportedStreams).toBe(1)
    expect(metrics.deviceAccess.channelSlots[0]).toMatchObject({
      key: 'channel-E-1',
      tone: 'red',
    })
    expect(metrics.deviceAccess.channelSlots[1]).toMatchObject({
      key: 'channel-E-2',
      tone: 'green',
    })
  })
})
