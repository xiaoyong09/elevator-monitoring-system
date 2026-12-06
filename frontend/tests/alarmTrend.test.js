import { describe, expect, it } from 'vitest'

import {
  getTrendBarWidth,
  normalizeAlarmTrendReport,
} from '../src/utils/alarmTrend'

describe('alarm trend helpers', () => {
  it('returns safe defaults for an empty report payload', () => {
    const result = normalizeAlarmTrendReport()

    expect(result.summary.total).toBe(0)
    expect(result.maxDailyTotal).toBe(1)
    expect(result.series).toEqual([])
    expect(result.typeRows).toEqual([])
    expect(result.statusRows).toEqual([])
    expect(result.topElevators).toEqual([])
  })

  it('sorts trend rows and computes max totals from report payload', () => {
    const result = normalizeAlarmTrendReport({
      summary: {
        total: 6,
        pending: 2,
        resolved_or_closed: 3,
        average_daily: 2,
        peak_day: { date: '2026-05-08', label: '05-08', total: 4 },
      },
      series: [
        { date: '2026-05-07', label: '05-07', total: 2, pending: 1, handling: 1, resolved: 0, closed: 0, by_type: { trap: 1, door_block: 1 } },
        { date: '2026-05-08', label: '05-08', total: 4, pending: 1, handling: 0, resolved: 2, closed: 1, by_type: { trap: 3, door_block: 1 } },
      ],
      by_type: { trap: 4, door_block: 2, offline: 0 },
      by_status: { pending: 2, handling: 1, resolved: 2, closed: 1 },
      top_elevators: [
        { elevator_id: 'b', elevator_name: 'B 栋电梯', total: 2 },
        { elevator_id: 'a', elevator_name: 'A 栋电梯', total: 4 },
      ],
    })

    expect(result.maxDailyTotal).toBe(4)
    expect(result.typeRows.map((item) => item.key)).toEqual(['trap', 'door_block'])
    expect(result.statusRows.map((item) => item.key)).toEqual(['pending', 'resolved', 'handling', 'closed'])
    expect(result.topElevators[0].elevatorName).toBe('甲 栋电梯')
  })

  it('builds proportional bar widths', () => {
    expect(getTrendBarWidth(3, 6)).toBe('50%')
    expect(getTrendBarWidth(0, 0)).toBe('0%')
  })
})
