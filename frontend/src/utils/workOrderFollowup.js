import { formatBusinessCode, localizeStatusCode } from './chineseDisplay'

const PUSH_ISSUE_LABELS = {
  missing_assignee: '\u5c1a\u672a\u914d\u7f6e\u8d23\u4efb\u4eba',
  missing_openid: '\u8d23\u4efb\u4eba\u7f3a\u5c11\u5fae\u4fe1\u63a5\u6536\u6807\u8bc6',
  wechat_disabled: '\u516c\u4f17\u53f7\u63a8\u9001\u672a\u542f\u7528',
  wechat_not_configured: '\u516c\u4f17\u53f7\u6a21\u677f\u6d88\u606f\u672a\u5b8c\u6210\u914d\u7f6e',
  wechat_service_unavailable: '\u516c\u4f17\u53f7\u63a8\u9001\u670d\u52a1\u4e0d\u53ef\u7528',
}

export const WORK_ORDER_QUICK_FILTER_OPTIONS = [
  { label: '\u5168\u90e8', value: '' },
  { label: '\u5df2\u8d85\u65f6', value: 'overdue' },
  { label: '\u63a8\u9001\u5931\u8d25', value: 'push_failed' },
  { label: '\u5df2\u63d0\u9192', value: 'reminded' },
  { label: '\u672a\u5206\u6d3e', value: 'unassigned' },
]

export const WORK_ORDER_STATUS_FILTER_OPTIONS = [
  { label: '\u5168\u90e8\u72b6\u6001', value: '' },
  { label: '\u5f85\u95ed\u73af', value: 'open' },
  { label: '\u5f85\u6d3e\u53d1', value: 'pending' },
  { label: '\u5df2\u901a\u77e5', value: 'notified' },
  { label: '\u5904\u7406\u4e2d', value: 'handling' },
  { label: '\u5df2\u89e3\u51b3', value: 'resolved' },
  { label: '\u5173\u95ed', value: 'closed' },
]

export const WORK_ORDER_DATE_FIELD_OPTIONS = [
  { label: '\u5173\u8054\u65f6\u95f4', value: 'activity' },
  { label: '\u521b\u5efa\u65f6\u95f4', value: 'created_at' },
  { label: '\u50ac\u529e\u65f6\u95f4', value: 'last_reminded_at' },
  { label: '\u95ed\u73af\u65f6\u95f4', value: 'resolved_at' },
]

export const WORK_ORDER_DATE_PRESET_OPTIONS = [
  { label: '\u4eca\u5929', value: 'today' },
  { label: '\u8fd17\u5929', value: 'last7' },
  { label: '\u8fd130\u5929', value: 'last30' },
]

const WORK_ORDER_QUICK_FILTER_VALUES = new Set(
  WORK_ORDER_QUICK_FILTER_OPTIONS.map((item) => item.value),
)

const WORK_ORDER_STATUS_FILTER_VALUES = new Set(
  WORK_ORDER_STATUS_FILTER_OPTIONS.map((item) => item.value),
)

const WORK_ORDER_DATE_FIELD_VALUES = new Set(
  WORK_ORDER_DATE_FIELD_OPTIONS.map((item) => item.value),
)

const WORK_ORDER_DATE_PRESET_VALUES = new Set(
  WORK_ORDER_DATE_PRESET_OPTIONS.map((item) => item.value),
)

const DAY_MS = 24 * 60 * 60 * 1000
const SHANGHAI_TIME_OFFSET_MS = 8 * 60 * 60 * 1000
const WEEKDAY_LABELS = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']

function normalizeText(value = '') {
  return String(value || '').trim()
}

function padNumber(value) {
  return String(value).padStart(2, '0')
}

function isDateOnlyText(value = '') {
  return /^\d{4}-\d{2}-\d{2}$/.test(normalizeText(value))
}

function normalizeReminderCount(value = 0) {
  const count = Number(value)
  if (!Number.isFinite(count) || count <= 0) {
    return 0
  }
  return Math.floor(count)
}

function normalizeTimestampMs(value = '') {
  const normalizedValue = normalizeText(value)
  if (!normalizedValue) {
    return 0
  }

  const parsed = new Date(normalizedValue)
  return Number.isNaN(parsed.getTime()) ? 0 : parsed.getTime()
}

export function getWorkOrderPushIssueText(workOrder = {}) {
  const messageError = normalizeText(workOrder.message_error)
  if (messageError) {
    return PUSH_ISSUE_LABELS[messageError] || localizeStatusCode(messageError, '推送异常')
  }

  if (normalizeText(workOrder.message_status) === 'failed') {
    return '\u6d88\u606f\u53d1\u9001\u5931\u8d25'
  }

  return ''
}

export function getWorkOrderReminderActionFeedback(workOrder = {}) {
  const issueText = getWorkOrderPushIssueText(workOrder)
  if (normalizeText(workOrder.message_status) === 'success') {
    return {
      success: true,
      message: workOrder.is_overdue ? '超时催办已发送' : '重新推送已提交',
    }
  }

  return {
    success: false,
    message: issueText ? `催办未发送：${issueText}` : '催办未发送，请检查公众号推送配置',
  }
}

export function buildWorkOrderReminderSummary(
  workOrder = {},
  formatTimestamp = (value) => normalizeText(value),
) {
  const reminderCount = normalizeReminderCount(workOrder.reminder_count)
  const lastRemindedAt = normalizeText(workOrder.last_reminded_at)
  const parts = []

  if (reminderCount > 0) {
    parts.push(`\u5df2\u63d0\u9192 ${reminderCount} \u6b21`)
  }

  if (lastRemindedAt) {
    const formatted = normalizeText(formatTimestamp(lastRemindedAt))
    if (formatted) {
      parts.push(`\u6700\u8fd1 ${formatted}`)
    }
  }

  return parts.join(' \u00b7 ') || '\u672a\u63d0\u9192'
}

export function normalizeWorkOrderQuickFilter(filterKey = '') {
  const normalizedKey = normalizeText(filterKey)
  return WORK_ORDER_QUICK_FILTER_VALUES.has(normalizedKey) ? normalizedKey : ''
}

export function normalizeWorkOrderStatusFilter(status = '') {
  const normalizedStatus = normalizeText(status)
  return WORK_ORDER_STATUS_FILTER_VALUES.has(normalizedStatus) ? normalizedStatus : ''
}

export function normalizeWorkOrderAssigneeFilter(assigneeId = '') {
  return normalizeText(assigneeId)
}

export function normalizeWorkOrderElevatorFilter(elevatorId = '') {
  return normalizeText(elevatorId)
}

export function normalizeWorkOrderDateField(dateField = 'activity') {
  const normalizedField = normalizeText(dateField)
  return WORK_ORDER_DATE_FIELD_VALUES.has(normalizedField) ? normalizedField : 'activity'
}

export function normalizeWorkOrderDateRange(dateRange = []) {
  const values = Array.isArray(dateRange) ? dateRange : []
  const startDate = isDateOnlyText(values[0]) ? normalizeText(values[0]) : ''
  const endDate = isDateOnlyText(values[1]) ? normalizeText(values[1]) : ''

  if (!startDate || !endDate) {
    return []
  }

  return startDate <= endDate
    ? [startDate, endDate]
    : [endDate, startDate]
}

function getWorkOrderOptionLabel(options = [], value = '') {
  const normalizedValue = normalizeText(value)
  if (!normalizedValue) {
    return ''
  }

  return options.find((item) => item.value === normalizedValue)?.label || ''
}

function appendUrlSearchParams(searchParams, key, value) {
  if (Array.isArray(value)) {
    value.forEach((item) => appendUrlSearchParams(searchParams, key, item))
    return
  }

  const normalizedValue = normalizeText(value)
  if (normalizedValue) {
    searchParams.append(key, normalizedValue)
  }
}

function getShanghaiDayIndex(value) {
  const timestampMs = typeof value === 'number'
    ? value
    : normalizeTimestampMs(value)
  if (!Number.isFinite(timestampMs) || timestampMs <= 0) {
    return -1
  }
  return Math.floor((timestampMs + SHANGHAI_TIME_OFFSET_MS) / DAY_MS)
}

function buildShanghaiDayMeta(dayIndex, currentDayIndex) {
  const shiftedDate = new Date(dayIndex * DAY_MS)
  const year = shiftedDate.getUTCFullYear()
  const month = shiftedDate.getUTCMonth() + 1
  const day = shiftedDate.getUTCDate()

  return {
    date: `${year}-${padNumber(month)}-${padNumber(day)}`,
    label: `${padNumber(month)}-${padNumber(day)}`,
    weekdayLabel: WEEKDAY_LABELS[shiftedDate.getUTCDay()],
    isToday: dayIndex === currentDayIndex,
    createdCount: 0,
    remindedCount: 0,
    resolvedCount: 0,
    totalActivity: 0,
  }
}

function buildShanghaiDateText(dayIndex) {
  const shiftedDate = new Date(dayIndex * DAY_MS)
  const year = shiftedDate.getUTCFullYear()
  const month = shiftedDate.getUTCMonth() + 1
  const day = shiftedDate.getUTCDate()
  return `${year}-${padNumber(month)}-${padNumber(day)}`
}

export function buildWorkOrderListRouteQuery(
  routeQuery = {},
  {
    quickFilter = '',
    status = '',
    elevatorId = '',
    assigneeId = '',
    dateField = 'activity',
    startDate = '',
    endDate = '',
  } = {},
) {
  const nextQuery = { ...(routeQuery || {}) }
  const normalizedQuickFilter = normalizeWorkOrderQuickFilter(quickFilter)
  const normalizedStatus = normalizeWorkOrderStatusFilter(status)
  const normalizedElevatorId = normalizeWorkOrderElevatorFilter(elevatorId)
  const normalizedAssigneeId = normalizeWorkOrderAssigneeFilter(assigneeId)
  const normalizedDateField = normalizeWorkOrderDateField(dateField)
  const normalizedDateRange = normalizeWorkOrderDateRange([startDate, endDate])

  if (normalizedQuickFilter) {
    nextQuery.quick_filter = normalizedQuickFilter
  } else {
    delete nextQuery.quick_filter
  }

  if (normalizedStatus) {
    nextQuery.status = normalizedStatus
  } else {
    delete nextQuery.status
  }

  if (normalizedElevatorId) {
    nextQuery.elevator_id = normalizedElevatorId
  } else {
    delete nextQuery.elevator_id
  }

  if (normalizedAssigneeId) {
    nextQuery.assignee_id = normalizedAssigneeId
  } else {
    delete nextQuery.assignee_id
  }

  if (normalizedDateRange.length === 2) {
    nextQuery.date_field = normalizedDateField
    nextQuery.start_date = normalizedDateRange[0]
    nextQuery.end_date = normalizedDateRange[1]
  } else {
    delete nextQuery.date_field
    delete nextQuery.start_date
    delete nextQuery.end_date
  }

  return nextQuery
}

export function buildWorkOrderQuickFilterRouteQuery(routeQuery = {}, filterKey = '') {
  return buildWorkOrderListRouteQuery(routeQuery, {
    quickFilter: filterKey,
    status: routeQuery.status,
    elevatorId: routeQuery.elevator_id,
    assigneeId: routeQuery.assignee_id,
    dateField: routeQuery.date_field,
    startDate: routeQuery.start_date,
    endDate: routeQuery.end_date,
  })
}

export function buildWorkOrderTrendDayRouteQuery(date = '') {
  const normalizedDateRange = normalizeWorkOrderDateRange([date, date])
  if (normalizedDateRange.length !== 2) {
    return {}
  }

  return buildWorkOrderListRouteQuery({}, {
    dateField: 'activity',
    startDate: normalizedDateRange[0],
    endDate: normalizedDateRange[1],
  })
}

export function buildWorkOrderDatePresetRange(presetKey = '', nowMs = Date.now()) {
  const normalizedPresetKey = normalizeText(presetKey)
  if (!WORK_ORDER_DATE_PRESET_VALUES.has(normalizedPresetKey)) {
    return []
  }

  const currentDayIndex = getShanghaiDayIndex(nowMs)
  if (currentDayIndex < 0) {
    return []
  }

  const daySpan = normalizedPresetKey === 'today'
    ? 0
    : normalizedPresetKey === 'last7'
      ? 6
      : 29

  return [
    buildShanghaiDateText(currentDayIndex - daySpan),
    buildShanghaiDateText(currentDayIndex),
  ]
}

export function resolveWorkOrderDatePreset(dateRange = [], nowMs = Date.now()) {
  const normalizedDateRange = normalizeWorkOrderDateRange(dateRange)
  if (normalizedDateRange.length !== 2) {
    return ''
  }

  for (const option of WORK_ORDER_DATE_PRESET_OPTIONS) {
    const presetRange = buildWorkOrderDatePresetRange(option.value, nowMs)
    if (
      presetRange[0] === normalizedDateRange[0]
      && presetRange[1] === normalizedDateRange[1]
    ) {
      return option.value
    }
  }

  return ''
}

export function buildWorkOrderDashboardMetricRouteQuery(metricKey = '', nowMs = Date.now()) {
  const recentDateRange = buildWorkOrderDatePresetRange('last7', nowMs)
  if (metricKey === 'open_current') {
    return buildWorkOrderListRouteQuery({}, {
      status: 'open',
    })
  }

  if (recentDateRange.length !== 2) {
    return {}
  }

  if (metricKey === 'created_recent') {
    return buildWorkOrderListRouteQuery({}, {
      dateField: 'created_at',
      startDate: recentDateRange[0],
      endDate: recentDateRange[1],
    })
  }

  if (metricKey === 'reminded_recent') {
    return buildWorkOrderListRouteQuery({}, {
      quickFilter: 'reminded',
      dateField: 'last_reminded_at',
      startDate: recentDateRange[0],
      endDate: recentDateRange[1],
    })
  }

  if (metricKey === 'resolved_recent') {
    return buildWorkOrderListRouteQuery({}, {
      dateField: 'resolved_at',
      startDate: recentDateRange[0],
      endDate: recentDateRange[1],
    })
  }

  return {}
}

export function buildWorkOrderActiveFilters({
  quickFilter = '',
  status = '',
  elevatorId = '',
  assigneeId = '',
  dateField = 'activity',
  startDate = '',
  endDate = '',
  assignees = [],
} = {}) {
  const normalizedQuickFilter = normalizeWorkOrderQuickFilter(quickFilter)
  const normalizedStatus = normalizeWorkOrderStatusFilter(status)
  const normalizedElevatorId = normalizeWorkOrderElevatorFilter(elevatorId)
  const normalizedAssigneeId = normalizeWorkOrderAssigneeFilter(assigneeId)
  const normalizedDateField = normalizeWorkOrderDateField(dateField)
  const normalizedDateRange = normalizeWorkOrderDateRange([startDate, endDate])
  const activeFilters = []

  if (normalizedQuickFilter) {
    activeFilters.push({
      key: 'quick_filter',
      label: '快捷筛选',
      value: getWorkOrderOptionLabel(WORK_ORDER_QUICK_FILTER_OPTIONS, normalizedQuickFilter),
    })
  }

  if (normalizedStatus) {
    activeFilters.push({
      key: 'status',
      label: '工单状态',
      value: getWorkOrderOptionLabel(WORK_ORDER_STATUS_FILTER_OPTIONS, normalizedStatus),
    })
  }

  if (normalizedElevatorId) {
    activeFilters.push({
      key: 'elevator_id',
      label: '电梯',
      value: formatBusinessCode(normalizedElevatorId, '电梯编号'),
    })
  }

  if (normalizedAssigneeId) {
    const matchedAssignee = Array.isArray(assignees)
      ? assignees.find((item) => normalizeText(item?.id) === normalizedAssigneeId)
      : null

    activeFilters.push({
      key: 'assignee_id',
      label: '责任人',
      value: normalizeText(matchedAssignee?.name) || formatBusinessCode(normalizedAssigneeId, '责任人编号'),
    })
  }

  if (normalizedDateRange.length === 2) {
    activeFilters.push({
      key: 'date_field',
      label: '\u65f6\u95f4\u7ef4\u5ea6',
      value: getWorkOrderOptionLabel(WORK_ORDER_DATE_FIELD_OPTIONS, normalizedDateField),
    })
    activeFilters.push({
      key: 'date_range',
      label: '\u65f6\u95f4\u8303\u56f4',
      value: `${normalizedDateRange[0]} \u81f3 ${normalizedDateRange[1]}`,
    })
  }

  return activeFilters
}

export function buildWorkOrderListShareUrl({
  origin = 'http://localhost',
  path = '/work-orders',
  routeQuery = {},
  quickFilter = '',
  status = '',
  elevatorId = '',
  assigneeId = '',
  dateField = 'activity',
  startDate = '',
  endDate = '',
} = {}) {
  const nextQuery = buildWorkOrderListRouteQuery(routeQuery, {
    quickFilter,
    status,
    elevatorId,
    assigneeId,
    dateField,
    startDate,
    endDate,
  })
  const url = new URL(path || '/work-orders', normalizeText(origin) || 'http://localhost')

  Object.entries(nextQuery).forEach(([key, value]) => {
    appendUrlSearchParams(url.searchParams, key, value)
  })

  return url.toString()
}

export function matchWorkOrderQuickFilter(workOrder = {}, filterKey = '') {
  const normalizedKey = normalizeWorkOrderQuickFilter(filterKey)
  if (!normalizedKey) {
    return true
  }

  if (normalizedKey === 'overdue') {
    return Boolean(workOrder.is_overdue)
  }

  if (normalizedKey === 'push_failed') {
    return normalizeText(workOrder.message_status) === 'failed'
  }

  if (normalizedKey === 'reminded') {
    return normalizeReminderCount(workOrder.reminder_count) > 0
  }

  if (normalizedKey === 'unassigned') {
    return !normalizeText(workOrder.assignee_id)
  }

  return true
}

export function buildWorkOrderQuickFilterStats(workOrders = []) {
  const items = Array.isArray(workOrders) ? workOrders : []
  return {
    total: items.length,
    overdueCount: items.filter((item) => matchWorkOrderQuickFilter(item, 'overdue')).length,
    pushFailedCount: items.filter((item) => matchWorkOrderQuickFilter(item, 'push_failed')).length,
    remindedCount: items.filter((item) => matchWorkOrderQuickFilter(item, 'reminded')).length,
    unassignedCount: items.filter((item) => matchWorkOrderQuickFilter(item, 'unassigned')).length,
  }
}

export function buildWorkOrderDashboardSnapshot(workOrders = [], nowMs = Date.now()) {
  const items = Array.isArray(workOrders) ? workOrders : []
  const snapshotStats = buildWorkOrderQuickFilterStats(items)
  const last24HoursStart = Number(nowMs) - (24 * 60 * 60 * 1000)
  const openCount = items.filter((item) => !['resolved', 'closed'].includes(normalizeText(item.status))).length
  const closedCount = Math.max(0, items.length - openCount)
  const createdLast24Hours = items.filter((item) => normalizeTimestampMs(item.created_at) >= last24HoursStart).length
  const remindedLast24Hours = items.filter((item) => normalizeTimestampMs(item.last_reminded_at) >= last24HoursStart).length
  const closureRate = items.length > 0
    ? `${Math.round((closedCount / items.length) * 100)}%`
    : '0%'

  return {
    total: items.length,
    openCount,
    closedCount,
    overdueCount: snapshotStats.overdueCount,
    unassignedCount: snapshotStats.unassignedCount,
    createdLast24Hours,
    remindedLast24Hours,
    closureRate,
  }
}

export function buildWorkOrderDashboardTrendReport(workOrders = [], nowMs = Date.now()) {
  const items = Array.isArray(workOrders) ? workOrders : []
  const currentDayIndex = getShanghaiDayIndex(nowMs)
  if (currentDayIndex < 0) {
    return {
      summary: {
        createdTotal: 0,
        remindedTotal: 0,
        resolvedTotal: 0,
      },
      series: [],
      maxDailyTotal: 0,
      maxCreatedCount: 0,
      maxRemindedCount: 0,
      maxResolvedCount: 0,
    }
  }

  const startDayIndex = currentDayIndex - 6
  const series = Array.from({ length: 7 }, (_, index) => (
    buildShanghaiDayMeta(startDayIndex + index, currentDayIndex)
  ))
  const seriesByDayIndex = new Map(
    series.map((item, index) => [startDayIndex + index, item]),
  )

  items.forEach((item) => {
    const createdDayIndex = getShanghaiDayIndex(item.created_at)
    const remindedDayIndex = getShanghaiDayIndex(item.last_reminded_at)
    const resolvedDayIndex = getShanghaiDayIndex(item.resolved_at)

    if (seriesByDayIndex.has(createdDayIndex)) {
      seriesByDayIndex.get(createdDayIndex).createdCount += 1
    }

    if (seriesByDayIndex.has(remindedDayIndex)) {
      seriesByDayIndex.get(remindedDayIndex).remindedCount += 1
    }

    if (seriesByDayIndex.has(resolvedDayIndex)) {
      seriesByDayIndex.get(resolvedDayIndex).resolvedCount += 1
    }
  })

  let maxDailyTotal = 0
  let maxCreatedCount = 0
  let maxRemindedCount = 0
  let maxResolvedCount = 0

  series.forEach((item) => {
    item.totalActivity = item.createdCount + item.remindedCount + item.resolvedCount
    maxDailyTotal = Math.max(maxDailyTotal, item.totalActivity)
    maxCreatedCount = Math.max(maxCreatedCount, item.createdCount)
    maxRemindedCount = Math.max(maxRemindedCount, item.remindedCount)
    maxResolvedCount = Math.max(maxResolvedCount, item.resolvedCount)
  })

  return {
    summary: {
      createdTotal: series.reduce((total, item) => total + item.createdCount, 0),
      remindedTotal: series.reduce((total, item) => total + item.remindedCount, 0),
      resolvedTotal: series.reduce((total, item) => total + item.resolvedCount, 0),
    },
    series,
    maxDailyTotal,
    maxCreatedCount,
    maxRemindedCount,
    maxResolvedCount,
  }
}
