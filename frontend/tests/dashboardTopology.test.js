import { describe, expect, it } from 'vitest'

import {
  buildDashboardTopologyNodes,
  buildDashboardTopologySummary,
} from '../src/utils/dashboardTopology'

describe('dashboard topology helpers', () => {
  it('builds visual nodes from elevator, stream, alarm, and work-order state', () => {
    const nodes = buildDashboardTopologyNodes({
      elevators: [
        { id: 'a', name: '2栋1单元', location: 'A座东梯', is_online: true },
        { id: 'b', name: '一栋1单元', location: 'B座西梯', is_online: false },
      ],
      diagnosticsMap: {
        a: {
          latestFrameAvailable: true,
          isConnected: true,
          fps: 12.4,
        },
        b: {
          latestFrameAvailable: false,
          isConnected: false,
          streamState: 'stream_disconnected',
        },
      },
      alarms: [
        { id: 'alarm-a', elevator_id: 'a', status: 'pending' },
        { id: 'alarm-b-closed', elevator_id: 'b', status: 'closed' },
      ],
      workOrders: [
        { id: 'wo-a', elevator_id: 'a', status: 'handling', is_overdue: true },
        { id: 'wo-b', elevator_id: 'b', status: 'resolved' },
      ],
    })

    expect(nodes).toEqual([
      {
        id: 'a',
        name: '2栋1单元',
        location: 'A座东梯',
        tone: 'red',
        statusLabel: '告警待处置',
        signalPercent: 100,
        frameLabel: '首帧正常',
        flowLabel: '12.4 帧/秒',
        alarmCount: 1,
        openWorkOrderCount: 1,
        overdueWorkOrderCount: 1,
      },
      {
        id: 'b',
        name: '一栋1单元',
        location: 'B座西梯',
        tone: 'blue',
        statusLabel: '离线待机',
        signalPercent: 18,
        frameLabel: '画面未接入',
        flowLabel: '等待取流',
        alarmCount: 0,
        openWorkOrderCount: 0,
        overdueWorkOrderCount: 0,
      },
    ])
  })

  it('summarizes topology health for a compact dashboard header', () => {
    const summary = buildDashboardTopologySummary([
      { tone: 'green' },
      { tone: 'red' },
      { tone: 'amber' },
      { tone: 'blue' },
    ])

    expect(summary).toEqual({
      total: 4,
      healthy: 1,
      risk: 2,
      offline: 1,
      headline: '1/4 路画面健康',
      detail: '2 路需关注 · 1 路离线',
    })
  })
})
