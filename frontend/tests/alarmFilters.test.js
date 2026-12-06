import { describe, expect, it } from 'vitest'

import {
  ALARM_DATE_PRESET_OPTIONS,
  buildAlarmDatePresetRange,
  buildAlarmListRouteQuery,
  normalizeAlarmListFilters,
  normalizeAlarmStatusFilter,
  normalizeAlarmTypeFilter,
  resolveAlarmDatePreset,
} from '../src/utils/alarmFilters'

describe('alarm list filter helpers', () => {
  it('normalizes supported alarm filters from route query', () => {
    expect(normalizeAlarmListFilters({
      elevator_id: ' elevator-1 ',
      status: 'pending',
      alarm_type: 'trap',
      start_date: '2026-05-09',
      end_date: '2026-05-08',
      ignored: 'value',
    })).toEqual({
      elevator_id: 'elevator-1',
      status: 'pending',
      alarm_type: 'trap',
      start_date: '2026-05-08',
      end_date: '2026-05-09',
    })
  })

  it('normalizes status and type filters to the supported set', () => {
    expect(normalizeAlarmStatusFilter('handling')).toBe('handling')
    expect(normalizeAlarmStatusFilter('unknown')).toBe('')
    expect(normalizeAlarmTypeFilter('door_block')).toBe('door_block')
    expect(normalizeAlarmTypeFilter('cabin_object')).toBe('')
    expect(normalizeAlarmTypeFilter('door_cycle')).toBe('door_cycle')
    expect(normalizeAlarmTypeFilter('other')).toBe('')
  })

  it('builds merged alarm list route query objects', () => {
    expect(buildAlarmListRouteQuery({
      page: '2',
      elevator_id: 'elevator-old',
      status: 'pending',
      start_date: '2026-05-08',
      end_date: '2026-05-09',
    }, {
      status: 'resolved',
      alarmType: 'offline',
      elevatorId: 'elevator-2',
      startDate: '2026-05-01',
      endDate: '2026-05-07',
    })).toEqual({
      page: '2',
      elevator_id: 'elevator-2',
      status: 'resolved',
      alarm_type: 'offline',
      start_date: '2026-05-01',
      end_date: '2026-05-07',
    })

    expect(buildAlarmListRouteQuery({
      status: 'resolved',
      alarm_type: 'offline',
      start_date: '2026-05-01',
      end_date: '2026-05-07',
    }, {
      status: '',
      alarmType: '',
      elevatorId: '',
      startDate: '',
      endDate: '',
    })).toEqual({})
  })

  it('builds alarm date preset ranges and resolves the active preset', () => {
    const now = new Date('2026-05-09T20:00:00+08:00').getTime()

    expect(ALARM_DATE_PRESET_OPTIONS.map((item) => item.value)).toEqual(['today', 'last7', 'last30'])
    expect(buildAlarmDatePresetRange('today', now)).toEqual(['2026-05-09', '2026-05-09'])
    expect(buildAlarmDatePresetRange('last7', now)).toEqual(['2026-05-03', '2026-05-09'])
    expect(buildAlarmDatePresetRange('last30', now)).toEqual(['2026-04-10', '2026-05-09'])
    expect(resolveAlarmDatePreset(['2026-05-09', '2026-05-09'], now)).toBe('today')
    expect(resolveAlarmDatePreset(['2026-05-03', '2026-05-09'], now)).toBe('last7')
    expect(resolveAlarmDatePreset(['2026-04-10', '2026-05-09'], now)).toBe('last30')
    expect(resolveAlarmDatePreset(['2026-05-01', '2026-05-09'], now)).toBe('')
  })
})
