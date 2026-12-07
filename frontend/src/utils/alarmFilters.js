import {
  DATE_PRESET_OPTIONS,
  buildDatePresetRange,
  normalizeDateRange,
  resolveDatePreset,
} from './filterDateRange'

export const ALARM_STATUS_FILTER_OPTIONS = [
  { label: '\u5168\u90e8\u72b6\u6001', value: '' },
  { label: '\u5f85\u5904\u7406', value: 'pending' },
  { label: '\u5904\u7406\u4e2d', value: 'handling' },
  { label: '\u5df2\u89e3\u51b3', value: 'resolved' },
  { label: '\u5df2\u5173\u95ed', value: 'closed' },
]

export const ALARM_TYPE_FILTER_OPTIONS = [
  { label: '\u5168\u90e8\u7c7b\u578b', value: '' },
  { label: '\u56f0\u4eba\u62a5\u8b66', value: 'trap' },
  { label: '\u6321\u95e8\u62a5\u8b66', value: 'door_block' },
  { label: '\u53cd\u590d\u5f00\u5173\u95e8', value: 'door_cycle' },
  { label: '\u7535\u52a8\u8f66\u5165\u68af', value: 'ebike' },
  { label: '\u8bbe\u5907\u79bb\u7ebf', value: 'offline' },
]

export const ALARM_DATE_PRESET_OPTIONS = DATE_PRESET_OPTIONS

const ALARM_STATUS_FILTER_VALUES = new Set(
  ALARM_STATUS_FILTER_OPTIONS.map((item) => item.value),
)

const ALARM_TYPE_FILTER_VALUES = new Set(
  ALARM_TYPE_FILTER_OPTIONS.map((item) => item.value),
)

function normalizeText(value = '') {
  return String(value || '').trim()
}

export function normalizeAlarmStatusFilter(status = '') {
  const normalizedStatus = normalizeText(status)
  return ALARM_STATUS_FILTER_VALUES.has(normalizedStatus) ? normalizedStatus : ''
}

export function normalizeAlarmTypeFilter(alarmType = '') {
  const normalizedType = normalizeText(alarmType)
  return ALARM_TYPE_FILTER_VALUES.has(normalizedType) ? normalizedType : ''
}

export function normalizeAlarmListFilters(source = {}) {
  const normalizedDateRange = normalizeDateRange([source.start_date, source.end_date])
  return {
    elevator_id: normalizeText(source.elevator_id),
    status: normalizeAlarmStatusFilter(source.status),
    alarm_type: normalizeAlarmTypeFilter(source.alarm_type),
    start_date: normalizedDateRange[0] || '',
    end_date: normalizedDateRange[1] || '',
  }
}

export function buildAlarmListRouteQuery(routeQuery = {}, {
  status = '',
  alarmType = '',
  elevatorId = '',
  startDate = '',
  endDate = '',
} = {}) {
  const nextQuery = { ...(routeQuery || {}) }
  const normalizedFilters = normalizeAlarmListFilters({
    status,
    alarm_type: alarmType,
    elevator_id: elevatorId,
    start_date: startDate,
    end_date: endDate,
  })

  if (normalizedFilters.elevator_id) {
    nextQuery.elevator_id = normalizedFilters.elevator_id
  } else {
    delete nextQuery.elevator_id
  }

  if (normalizedFilters.status) {
    nextQuery.status = normalizedFilters.status
  } else {
    delete nextQuery.status
  }

  if (normalizedFilters.alarm_type) {
    nextQuery.alarm_type = normalizedFilters.alarm_type
  } else {
    delete nextQuery.alarm_type
  }

  if (normalizedFilters.start_date && normalizedFilters.end_date) {
    nextQuery.start_date = normalizedFilters.start_date
    nextQuery.end_date = normalizedFilters.end_date
  } else {
    delete nextQuery.start_date
    delete nextQuery.end_date
  }

  return nextQuery
}

export function buildAlarmDatePresetRange(presetKey = '', nowMs = Date.now()) {
  return buildDatePresetRange(presetKey, nowMs)
}

export function resolveAlarmDatePreset(dateRange = [], nowMs = Date.now()) {
  return resolveDatePreset(dateRange, nowMs)
}
