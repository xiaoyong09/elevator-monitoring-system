import { describe, expect, it } from 'vitest'

import {
  buildWorkOrderActiveFilters,
  buildWorkOrderDashboardMetricRouteQuery,
  buildWorkOrderDashboardSnapshot,
  buildWorkOrderDashboardTrendReport,
  buildWorkOrderDatePresetRange,
  buildWorkOrderListRouteQuery,
  buildWorkOrderListShareUrl,
  buildWorkOrderQuickFilterRouteQuery,
  buildWorkOrderTrendDayRouteQuery,
  buildWorkOrderQuickFilterStats,
  buildWorkOrderReminderSummary,
  getWorkOrderReminderActionFeedback,
  getWorkOrderPushIssueText,
  matchWorkOrderQuickFilter,
  normalizeWorkOrderAssigneeFilter,
  normalizeWorkOrderDateField,
  normalizeWorkOrderDateRange,
  normalizeWorkOrderElevatorFilter,
  normalizeWorkOrderQuickFilter,
  resolveWorkOrderDatePreset,
  normalizeWorkOrderStatusFilter,
} from '../src/utils/workOrderFollowup'

describe('work order follow-up helpers', () => {
  it('summarizes reminder count with the latest reminder timestamp', () => {
    const formatTimestamp = (value) => (
      value === '2026-05-09T18:02:18' ? '2026/5/9 18:02:18' : '-'
    )

    expect(buildWorkOrderReminderSummary({
      reminder_count: 2,
      last_reminded_at: '2026-05-09T18:02:18',
    }, formatTimestamp)).toBe('\u5df2\u63d0\u9192 2 \u6b21 \u00b7 \u6700\u8fd1 2026/5/9 18:02:18')
  })

  it('returns a stable fallback before any reminder is sent', () => {
    expect(buildWorkOrderReminderSummary({}, (value) => value)).toBe('\u672a\u63d0\u9192')
  })

  it('maps common push failure reasons to readable text', () => {
    expect(getWorkOrderPushIssueText({
      message_status: 'failed',
      message_error: 'missing_openid',
    })).toBe('\u8d23\u4efb\u4eba\u7f3a\u5c11\u5fae\u4fe1\u63a5\u6536\u6807\u8bc6')
  })

  it('treats pending missing assignee as a visible setup blocker', () => {
    expect(getWorkOrderPushIssueText({
      message_status: 'pending',
      message_error: 'missing_assignee',
    })).toBe('\u5c1a\u672a\u914d\u7f6e\u8d23\u4efb\u4eba')
  })

  it('returns an empty issue text for healthy push states', () => {
    expect(getWorkOrderPushIssueText({
      message_status: 'success',
      message_error: '',
      message_id: 'msg-1',
    })).toBe('')
  })

  it('builds failed reminder action feedback from push status', () => {
    expect(getWorkOrderReminderActionFeedback({
      is_overdue: true,
      message_status: 'failed',
      message_error: 'wechat_disabled',
    })).toEqual({
      success: false,
      message: '催办未发送：公众号推送未启用',
    })
  })

  it('matches overdue, push-failed, reminded, and unassigned quick filters', () => {
    const sample = {
      assignee_id: '',
      is_overdue: true,
      message_status: 'failed',
      reminder_count: 2,
    }

    expect(matchWorkOrderQuickFilter(sample, 'overdue')).toBe(true)
    expect(matchWorkOrderQuickFilter(sample, 'push_failed')).toBe(true)
    expect(matchWorkOrderQuickFilter(sample, 'reminded')).toBe(true)
    expect(matchWorkOrderQuickFilter(sample, 'unassigned')).toBe(true)
    expect(matchWorkOrderQuickFilter(sample, '')).toBe(true)
  })

  it('builds dashboard-friendly quick filter stats from work orders', () => {
    expect(buildWorkOrderQuickFilterStats([
      { id: 'wo-1', is_overdue: true, message_status: 'failed', reminder_count: 2, assignee_id: 'a-1' },
      { id: 'wo-2', is_overdue: false, message_status: 'pending', reminder_count: 1, assignee_id: '' },
      { id: 'wo-3', is_overdue: false, message_status: 'success', reminder_count: 0, assignee_id: 'a-2' },
    ])).toEqual({
      total: 3,
      overdueCount: 1,
      pushFailedCount: 1,
      remindedCount: 2,
      unassignedCount: 1,
    })
  })

  it('normalizes quick filter query values to the supported set', () => {
    expect(normalizeWorkOrderQuickFilter('push_failed')).toBe('push_failed')
    expect(normalizeWorkOrderQuickFilter('unassigned')).toBe('unassigned')
    expect(normalizeWorkOrderQuickFilter('unknown-filter')).toBe('')
    expect(normalizeWorkOrderQuickFilter()).toBe('')
  })

  it('normalizes status and assignee filters for the work-order list query', () => {
    expect(normalizeWorkOrderStatusFilter('pending')).toBe('pending')
    expect(normalizeWorkOrderStatusFilter('open')).toBe('open')
    expect(normalizeWorkOrderStatusFilter('unknown-status')).toBe('')
    expect(normalizeWorkOrderElevatorFilter(' elevator-1 ')).toBe('elevator-1')
    expect(normalizeWorkOrderElevatorFilter()).toBe('')
    expect(normalizeWorkOrderAssigneeFilter(' assignee-1 ')).toBe('assignee-1')
    expect(normalizeWorkOrderAssigneeFilter()).toBe('')
  })

  it('normalizes supported date filter fields and range values', () => {
    expect(normalizeWorkOrderDateField('created_at')).toBe('created_at')
    expect(normalizeWorkOrderDateField('unknown-field')).toBe('activity')
    expect(normalizeWorkOrderDateRange(['2026-05-08', '2026-05-09'])).toEqual(['2026-05-08', '2026-05-09'])
    expect(normalizeWorkOrderDateRange(['2026-05-09', '2026-05-08'])).toEqual(['2026-05-08', '2026-05-09'])
    expect(normalizeWorkOrderDateRange(['2026-05-08', ''])).toEqual([])
  })

  it('builds route query objects when switching quick filters', () => {
    expect(buildWorkOrderQuickFilterRouteQuery({
      alarm_id: 'alarm-1',
      elevator_id: 'elevator-1',
      quick_filter: 'overdue',
      status: 'pending',
    }, 'unassigned')).toEqual({
      alarm_id: 'alarm-1',
      elevator_id: 'elevator-1',
      quick_filter: 'unassigned',
      status: 'pending',
    })

    expect(buildWorkOrderQuickFilterRouteQuery({
      alarm_id: 'alarm-1',
      elevator_id: 'elevator-1',
      quick_filter: 'push_failed',
      status: 'pending',
    }, '')).toEqual({
      alarm_id: 'alarm-1',
      elevator_id: 'elevator-1',
      status: 'pending',
    })
  })

  it('builds merged route query objects for work-order list filters', () => {
    expect(buildWorkOrderListRouteQuery({
      alarm_id: 'alarm-1',
      quick_filter: 'overdue',
      status: 'pending',
      elevator_id: 'elevator-old',
      assignee_id: 'assignee-old',
      date_field: 'created_at',
      start_date: '2026-05-08',
      end_date: '2026-05-09',
    }, {
      quickFilter: 'push_failed',
      status: 'resolved',
      elevatorId: 'elevator-2',
      assigneeId: 'assignee-2',
      dateField: 'resolved_at',
      startDate: '2026-05-01',
      endDate: '2026-05-07',
    })).toEqual({
      alarm_id: 'alarm-1',
      quick_filter: 'push_failed',
      status: 'resolved',
      elevator_id: 'elevator-2',
      assignee_id: 'assignee-2',
      date_field: 'resolved_at',
      start_date: '2026-05-01',
      end_date: '2026-05-07',
    })

    expect(buildWorkOrderListRouteQuery({
      alarm_id: 'alarm-1',
      quick_filter: 'push_failed',
      status: 'resolved',
      elevator_id: 'elevator-2',
      assignee_id: 'assignee-2',
      date_field: 'activity',
      start_date: '2026-05-01',
      end_date: '2026-05-07',
    }, {
      quickFilter: '',
      status: '',
      elevatorId: '',
      assigneeId: '',
      dateField: 'activity',
      startDate: '',
      endDate: '',
    })).toEqual({
      alarm_id: 'alarm-1',
    })
  })

  it('builds active filter badges for the work-order list', () => {
    expect(buildWorkOrderActiveFilters({
      quickFilter: 'overdue',
      status: 'handling',
      elevatorId: 'elevator-1',
      assigneeId: 'assignee-1',
      dateField: 'resolved_at',
      startDate: '2026-05-08',
      endDate: '2026-05-09',
      assignees: [
        { id: 'assignee-1', name: '张三' },
        { id: 'assignee-2', name: '李四' },
      ],
    })).toEqual([
      { key: 'quick_filter', label: '快捷筛选', value: '已超时' },
      { key: 'status', label: '工单状态', value: '处理中' },
      { key: 'elevator_id', label: '电梯', value: '电梯编号396626' },
      { key: 'assignee_id', label: '责任人', value: '张三' },
      { key: 'date_field', label: '时间维度', value: '闭环时间' },
      { key: 'date_range', label: '时间范围', value: '2026-05-08 至 2026-05-09' },
    ])
  })

  it('builds active filter badges for virtual open status', () => {
    expect(buildWorkOrderActiveFilters({
      status: 'open',
    })).toEqual([
      { key: 'status', label: '工单状态', value: '待闭环' },
    ])
  })

  it('builds a shareable work-order list url for the current filters', () => {
    const url = new URL(buildWorkOrderListShareUrl({
      origin: 'http://127.0.0.1:3000',
      path: '/work-orders',
      routeQuery: { alarm_id: 'alarm-1' },
      quickFilter: 'push_failed',
      status: 'resolved',
      elevatorId: 'elevator-2',
      assigneeId: 'assignee-2',
      dateField: 'activity',
      startDate: '2026-05-08',
      endDate: '2026-05-09',
    }))

    expect(url.pathname).toBe('/work-orders')
    expect(Object.fromEntries(url.searchParams.entries())).toEqual({
      alarm_id: 'alarm-1',
      quick_filter: 'push_failed',
      status: 'resolved',
      elevator_id: 'elevator-2',
      assignee_id: 'assignee-2',
      date_field: 'activity',
      start_date: '2026-05-08',
      end_date: '2026-05-09',
    })
  })

  it('builds a clean work-order route query for a dashboard trend day', () => {
    expect(buildWorkOrderTrendDayRouteQuery('2026-05-09')).toEqual({
      date_field: 'activity',
      start_date: '2026-05-09',
      end_date: '2026-05-09',
    })

    expect(buildWorkOrderTrendDayRouteQuery('')).toEqual({})
    expect(buildWorkOrderTrendDayRouteQuery('2026/05/09')).toEqual({})
  })

  it('builds relative date preset ranges and resolves the active preset', () => {
    const now = new Date('2026-05-09T20:00:00+08:00').getTime()

    expect(buildWorkOrderDatePresetRange('today', now)).toEqual(['2026-05-09', '2026-05-09'])
    expect(buildWorkOrderDatePresetRange('last7', now)).toEqual(['2026-05-03', '2026-05-09'])
    expect(buildWorkOrderDatePresetRange('last30', now)).toEqual(['2026-04-10', '2026-05-09'])
    expect(buildWorkOrderDatePresetRange('custom', now)).toEqual([])

    expect(resolveWorkOrderDatePreset(['2026-05-09', '2026-05-09'], now)).toBe('today')
    expect(resolveWorkOrderDatePreset(['2026-05-03', '2026-05-09'], now)).toBe('last7')
    expect(resolveWorkOrderDatePreset(['2026-04-10', '2026-05-09'], now)).toBe('last30')
    expect(resolveWorkOrderDatePreset(['2026-05-01', '2026-05-09'], now)).toBe('')
  })

  it('builds dashboard metric route queries for drill-down cards', () => {
    const now = new Date('2026-05-09T20:00:00+08:00').getTime()

    expect(buildWorkOrderDashboardMetricRouteQuery('created_recent', now)).toEqual({
      date_field: 'created_at',
      start_date: '2026-05-03',
      end_date: '2026-05-09',
    })

    expect(buildWorkOrderDashboardMetricRouteQuery('reminded_recent', now)).toEqual({
      quick_filter: 'reminded',
      date_field: 'last_reminded_at',
      start_date: '2026-05-03',
      end_date: '2026-05-09',
    })

    expect(buildWorkOrderDashboardMetricRouteQuery('resolved_recent', now)).toEqual({
      date_field: 'resolved_at',
      start_date: '2026-05-03',
      end_date: '2026-05-09',
    })

    expect(buildWorkOrderDashboardMetricRouteQuery('open_current', now)).toEqual({
      status: 'open',
    })
  })

  it('builds a dashboard snapshot for recent work-order activity', () => {
    const now = new Date('2026-05-09T20:00:00+08:00').getTime()

    expect(buildWorkOrderDashboardSnapshot([
      {
        id: 'wo-1',
        status: 'pending',
        is_overdue: true,
        assignee_id: '',
        reminder_count: 2,
        created_at: '2026-05-09T10:00:00+08:00',
        last_reminded_at: '2026-05-09T18:00:00+08:00',
      },
      {
        id: 'wo-2',
        status: 'closed',
        is_overdue: false,
        assignee_id: 'assignee-1',
        reminder_count: 0,
        created_at: '2026-05-08T22:00:00+08:00',
        last_reminded_at: '',
      },
      {
        id: 'wo-3',
        status: 'resolved',
        is_overdue: false,
        assignee_id: 'assignee-2',
        reminder_count: 1,
        created_at: '2026-05-07T10:00:00+08:00',
        last_reminded_at: '2026-05-08T08:00:00+08:00',
      },
    ], now)).toEqual({
      total: 3,
      openCount: 1,
      closedCount: 2,
      overdueCount: 1,
      unassignedCount: 1,
      createdLast24Hours: 2,
      remindedLast24Hours: 1,
      closureRate: '67%',
    })
  })

  it('builds a 7-day dashboard trend report from work-order activity', () => {
    const now = new Date('2026-05-09T20:00:00+08:00').getTime()

    const report = buildWorkOrderDashboardTrendReport([
      {
        id: 'wo-1',
        status: 'pending',
        created_at: '2026-05-09T10:00:00+08:00',
        last_reminded_at: '2026-05-09T18:00:00+08:00',
        resolved_at: '',
      },
      {
        id: 'wo-2',
        status: 'resolved',
        created_at: '2026-05-09T09:00:00+08:00',
        last_reminded_at: '',
        resolved_at: '2026-05-09T19:00:00+08:00',
      },
      {
        id: 'wo-3',
        status: 'closed',
        created_at: '2026-05-08T11:00:00+08:00',
        last_reminded_at: '2026-05-08T12:00:00+08:00',
        resolved_at: '2026-05-08T17:00:00+08:00',
      },
      {
        id: 'wo-4',
        status: 'handling',
        created_at: '2026-05-04T08:00:00+08:00',
        last_reminded_at: '',
        resolved_at: '',
      },
      {
        id: 'wo-5',
        status: 'handling',
        created_at: '2026-05-02T23:00:00+08:00',
        last_reminded_at: '2026-05-03T09:00:00+08:00',
        resolved_at: '',
      },
    ], now)

    expect(report.summary).toEqual({
      createdTotal: 4,
      remindedTotal: 3,
      resolvedTotal: 2,
    })
    expect(report.maxDailyTotal).toBe(4)
    expect(report.maxCreatedCount).toBe(2)
    expect(report.maxRemindedCount).toBe(1)
    expect(report.maxResolvedCount).toBe(1)
    expect(report.series).toHaveLength(7)
    expect(report.series[0]).toMatchObject({
      date: '2026-05-03',
      label: '05-03',
      createdCount: 0,
      remindedCount: 1,
      resolvedCount: 0,
      totalActivity: 1,
      isToday: false,
    })
    expect(report.series[5]).toMatchObject({
      date: '2026-05-08',
      label: '05-08',
      createdCount: 1,
      remindedCount: 1,
      resolvedCount: 1,
      totalActivity: 3,
      isToday: false,
    })
    expect(report.series[6]).toMatchObject({
      date: '2026-05-09',
      label: '05-09',
      createdCount: 2,
      remindedCount: 1,
      resolvedCount: 1,
      totalActivity: 4,
      isToday: true,
    })
  })
})
