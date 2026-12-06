import { describe, expect, it } from 'vitest'

import {
  buildDeviceDirectory,
  inferDeviceBuilding,
  inferDeviceUnit,
} from '../src/utils/deviceDirectory'

describe('device directory helpers', () => {
  it('infers building and unit labels from existing fields or device names', () => {
    expect(inferDeviceBuilding({ name: '2栋1单元' })).toBe('2栋')
    expect(inferDeviceUnit({ name: '2栋1单元' })).toBe('1单元')
    expect(inferDeviceBuilding({ building: '甲座', name: '客梯01' })).toBe('甲座')
    expect(inferDeviceUnit({ unit: '西单元', name: '客梯01' })).toBe('西单元')
    expect(inferDeviceBuilding({ name: '轿厢通道' })).toBe('未分楼栋')
    expect(inferDeviceUnit({ name: '轿厢通道' })).toBe('未分单元')
  })

  it('groups elevators by building and unit with status counts', () => {
    const directory = buildDeviceDirectory({
      elevators: [
        { id: 'a', name: '2栋1单元-客梯01', is_online: true, rtsp_url: 'rtsp://a' },
        { id: 'b', name: '2栋1单元-客梯02', is_online: false, rtsp_url: 'rtsp://b' },
        { id: 'c', name: '1栋2单元-消防梯', is_online: false, rtsp_url: '' },
      ],
      alarms: [
        { id: 'alarm-a', elevator_id: 'a', status: 'pending' },
        { id: 'alarm-b-closed', elevator_id: 'b', status: 'closed' },
      ],
    })

    expect(directory.counts).toEqual({
      all: 3,
      alarm: 1,
      online: 0,
      offline: 1,
      missing: 1,
    })
    expect(directory.groups.map((group) => group.label)).toEqual(['1栋', '2栋'])
    expect(directory.groups[1]).toMatchObject({
      label: '2栋',
      total: 2,
      onlineCount: 1,
      alarmCount: 1,
    })
    expect(directory.groups[1].units[0]).toMatchObject({
      label: '1单元',
      total: 2,
      onlineCount: 1,
      alarmCount: 1,
    })
  })

  it('filters by keyword and directory status', () => {
    const directory = buildDeviceDirectory({
      elevators: [
        { id: 'a', name: '2栋1单元-客梯01', location: '东侧机房', is_online: true, rtsp_url: 'rtsp://a' },
        { id: 'b', name: '2栋2单元-客梯02', location: '西侧机房', is_online: false, rtsp_url: 'rtsp://b' },
        { id: 'c', name: '1栋1单元-消防梯', location: '南侧机房', is_online: false, rtsp_url: '' },
      ],
      keyword: '西侧',
      statusFilter: 'offline',
    })

    expect(directory.matched).toBe(1)
    expect(directory.groups).toHaveLength(1)
    expect(directory.groups[0].units[0].devices[0]).toMatchObject({
      id: 'b',
      directoryStatus: 'offline',
      directoryStatusLabel: '离线',
    })
  })
})
