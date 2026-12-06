import { describe, expect, it } from 'vitest'

import {
  buildDashboardVisualMetrics,
  buildSparklinePoints,
  getShanghaiDayStartMs,
} from '../src/utils/dashboardVisuals'

describe('dashboard visual metrics', () => {
  it('keeps the dashboard visual window stable within the same Shanghai day', () => {
    const morning = Date.parse('2026-06-04T08:00:00+08:00')
    const evening = Date.parse('2026-06-04T23:59:30+08:00')

    expect(getShanghaiDayStartMs(morning)).toBe(Date.parse('2026-06-04T00:00:00+08:00'))
    expect(getShanghaiDayStartMs(evening)).toBe(getShanghaiDayStartMs(morning))

    const input = {
      alarms: [
        { id: 'a-1', occurred_at: '2026-06-04T09:10:00+08:00', status: 'pending' },
        { id: 'a-2', occurred_at: '2026-06-03T22:10:00+08:00', status: 'resolved' },
      ],
      workOrders: [
        { id: 'w-1', status: 'closed', created_at: '2026-06-04T08:30:00+08:00', closed_at: '2026-06-04T10:30:00+08:00' },
      ],
    }

    expect(buildDashboardVisualMetrics({ ...input, nowMs: morning }).alarmHeat.series)
      .toEqual(buildDashboardVisualMetrics({ ...input, nowMs: evening }).alarmHeat.series)
  })

  it('builds safe empty-state visual data', () => {
    const result = buildDashboardVisualMetrics({
      elevators: [],
      alarms: [],
      workOrders: [],
      nowMs: Date.parse('2026-06-04T08:00:00+08:00'),
    })

    expect(result.deviceAccess).toMatchObject({
      total: 0,
      running: 0,
      offline: 0,
      runningRate: 0,
      runningRateLabel: '0%',
      runningRatioLabel: '0/0',
    })
    expect(result.alarmHeat.total7Days).toBe(0)
    expect(result.alarmHeat.sparklinePoints).not.toBe('')
    expect(result.workOrderLoop.closureRateLabel).toBe('0%')
    expect(result.workOrderFlow.series).toHaveLength(7)
  })

  it('aggregates device access, alarm heat, and work-order closure data', () => {
    const result = buildDashboardVisualMetrics({
      elevators: [
        { id: 'e-1', is_online: true },
        { id: 'e-2', is_online: false },
        { id: 'e-3', is_online: true },
      ],
      alarms: [
        { id: 'a-1', occurred_at: '2026-06-04T09:10:00+08:00', status: 'pending' },
        { id: 'a-2', occurred_at: '2026-06-03T22:10:00+08:00', status: 'resolved' },
        { id: 'a-3', occurred_at: '2026-05-23T22:10:00+08:00', status: 'pending' },
      ],
      workOrders: [
        {
          id: 'w-1',
          status: 'closed',
          created_at: '2026-06-04T08:30:00+08:00',
          resolved_at: '2026-06-04T10:30:00+08:00',
        },
        {
          id: 'w-2',
          status: 'pending',
          created_at: '2026-06-03T08:30:00+08:00',
          is_overdue: true,
        },
      ],
      nowMs: Date.parse('2026-06-04T12:00:00+08:00'),
    })

    expect(result.deviceAccess.runningRate).toBe(67)
    expect(result.deviceAccess.runningRatioLabel).toBe('2/3')
    expect(result.deviceAccess.channelSlots.filter((slot) => slot.tone === 'green')).toHaveLength(2)
    expect(result.alarmHeat.total7Days).toBe(2)
    expect(result.alarmHeat.todayCount).toBe(1)
    expect(result.alarmHeat.pendingCount).toBe(1)
    expect(result.alarmHeat.peakLabel).toBe('昨日')
    expect(result.workOrderLoop).toMatchObject({
      total: 2,
      closed: 1,
      open: 1,
      overdue: 1,
      closureRate: 50,
      closureRateLabel: '50%',
    })
    expect(result.workOrderFlow.series.at(-1)).toMatchObject({
      label: '今日',
      createdCount: 1,
      resolvedCount: 1,
    })
  })
})

describe('buildSparklinePoints', () => {
  it('returns stable points for proportional sparkline rendering', () => {
    expect(buildSparklinePoints([0, 3, 6], { width: 120, height: 60, padding: 10 })).toBe('10,50 60,30 110,10')
    expect(buildSparklinePoints([], { width: 120, height: 60, padding: 10 })).toBe('10,50 110,50')
  })
})
