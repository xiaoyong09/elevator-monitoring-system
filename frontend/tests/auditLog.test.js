import { describe, expect, it } from 'vitest'

import {
  buildAlarmAuditRouteQuery,
  buildAuditActorSummary,
  buildAuditDatePresetRange,
  buildAuditDetailSummary,
  buildAuditLogRouteQuery,
  buildWorkOrderAuditGroups,
  buildWorkOrderAuditRouteQuery,
  getAuditActionTagType,
  normalizeAuditLogFilters,
  resolveAuditDatePreset,
} from '../src/utils/auditLog'

describe('audit log helpers', () => {
  it('summarizes config change details with sensitive fields', () => {
    const result = buildAuditDetailSummary({
      action: 'config.update',
      details: {
        changed_fields: ['enable_push', 'operator_token'],
        sensitive_fields: ['operator_token'],
      },
    })

    expect(result).toBe('变更字段：启用推送、操作令牌；含敏感字段：操作令牌')
  })

  it('summarizes actor mode and client host', () => {
    const result = buildAuditActorSummary({
      actor: {
        mode: 'shared_token',
        client_host: '127.0.0.1',
        token_present: true,
      },
    })

    expect(result).toBe('共享令牌，127.0.0.1，已携带令牌')
  })

  it('marks mutating audit actions with warning tag', () => {
    expect(getAuditActionTagType('monitor.stop')).toBe('warning')
    expect(getAuditActionTagType('config.update')).toBe('info')
  })

  it('normalizes audit route query into stable filter fields', () => {
    expect(normalizeAuditLogFilters({
      action: 'alarm.resolve',
      resource_type: 'alarm',
      resource_id: 'alarm-1',
      query: ' smoke ',
      start_date: '2026-05-09',
      end_date: '2026-05-08',
      ignored: 'value',
    })).toEqual({
      action: 'alarm.resolve',
      resource_type: 'alarm',
      resource_id: 'alarm-1',
      query: 'smoke',
      start_date: '2026-05-08',
      end_date: '2026-05-09',
    })
  })

  it('builds route query objects with active audit date filters', () => {
    expect(buildAuditLogRouteQuery({
      action: 'work_order.note',
      resource_type: 'work_order',
      resource_id: 'wo-1',
      query: ' crew ',
      start_date: '2026-05-08',
      end_date: '2026-05-09',
    })).toEqual({
      action: 'work_order.note',
      resource_type: 'work_order',
      resource_id: 'wo-1',
      query: 'crew',
      start_date: '2026-05-08',
      end_date: '2026-05-09',
    })
  })

  it('builds exact audit route query for one alarm', () => {
    expect(buildAlarmAuditRouteQuery('alarm-1')).toEqual({
      resource_type: 'alarm',
      resource_id: 'alarm-1',
    })
  })

  it('builds related alarm audit query from a work order', () => {
    expect(buildWorkOrderAuditRouteQuery({
      id: 'work-order-1',
      alarm_id: 'alarm-9',
    })).toEqual({
      resource_type: 'work_order',
      resource_id: 'work-order-1',
    })
  })

  it('summarizes work order status, assignee, and message details', () => {
    const result = buildAuditDetailSummary({
      action: 'work_order.update_status',
      details: {
        from_status: 'notified',
        to_status: 'handling',
        from_assignee_name: 'Old Owner',
        to_assignee_name: 'New Owner',
        message_status: 'success',
        message_id: 'wechat-1',
        note: 'crew acknowledged',
      },
    })

    expect(result).toContain('状态：已通知 至 处理中')
    expect(result).toContain('责任人：未分配 至 责任人')
    expect(result).toContain('消息编号')
    expect(result).toContain('现场备注')
    expect(result).not.toMatch(/[A-Za-z]/)
  })

  it('groups work order audit events by resource and orders timeline entries', () => {
    const groups = buildWorkOrderAuditGroups([
      {
        timestamp: '2026-05-09T09:00:00',
        action: 'work_order.dispatch',
        resource_type: 'work_order',
        resource_id: 'work-order-2',
        resource_name: 'WO-2',
        details: {
          elevator_name: 'Tower B',
          status: 'notified',
          assignee_name: 'Bob',
          message_status: 'success',
          message_id: 'msg-2',
        },
      },
      {
        timestamp: '2026-05-09T08:00:00',
        action: 'work_order.create',
        resource_type: 'work_order',
        resource_id: 'work-order-1',
        resource_name: 'WO-1',
        details: {
          elevator_name: 'Tower A',
          status: 'pending',
        },
      },
      {
        timestamp: '2026-05-09T08:10:00',
        action: 'work_order.assign',
        resource_type: 'work_order',
        resource_id: 'work-order-1',
        resource_name: 'WO-1',
        details: {
          elevator_name: 'Tower A',
          status: 'pending',
          to_assignee_name: 'Alice',
          assignee_name: 'Alice',
        },
      },
      {
        timestamp: '2026-05-09T09:15:00',
        action: 'work_order.note',
        resource_type: 'work_order',
        resource_id: 'work-order-2',
        resource_name: 'WO-2',
        details: {
          elevator_name: 'Tower B',
          status: 'handling',
          assignee_name: 'Bob',
          note: 'crew on site',
        },
      },
    ])

    expect(groups).toHaveLength(2)
    expect(groups[0].resourceId).toBe('work-order-2')
    expect(groups[0].latestStatus).toBe('handling')
    expect(groups[0].timelineItems.map((item) => item.action)).toEqual([
      'work_order.dispatch',
      'work_order.note',
    ])

    expect(groups[1].resourceId).toBe('work-order-1')
    expect(groups[1].assigneeName).toBe('责任人')
    expect(groups[1].timelineItems.map((item) => item.action)).toEqual([
      'work_order.create',
      'work_order.assign',
    ])
  })

  it('builds audit date preset ranges and resolves the active preset', () => {
    const now = new Date('2026-05-09T20:00:00+08:00').getTime()

    expect(buildAuditDatePresetRange('today', now)).toEqual(['2026-05-09', '2026-05-09'])
    expect(buildAuditDatePresetRange('last7', now)).toEqual(['2026-05-03', '2026-05-09'])
    expect(buildAuditDatePresetRange('last30', now)).toEqual(['2026-04-10', '2026-05-09'])
    expect(resolveAuditDatePreset(['2026-05-09', '2026-05-09'], now)).toBe('today')
    expect(resolveAuditDatePreset(['2026-05-03', '2026-05-09'], now)).toBe('last7')
    expect(resolveAuditDatePreset(['2026-04-10', '2026-05-09'], now)).toBe('last30')
    expect(resolveAuditDatePreset(['2026-05-01', '2026-05-09'], now)).toBe('')
  })
})
