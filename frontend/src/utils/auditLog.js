import {
  DATE_PRESET_OPTIONS,
  buildDatePresetRange,
  normalizeDateRange,
  resolveDatePreset,
} from './filterDateRange'
import {
  formatBusinessCode,
  formatEntityName,
  hasLatinText,
  localizeFieldLabel,
  localizeFreeText,
  localizeStatusCode,
} from './chineseDisplay'

const ACTION_LABELS = {
  'config.update': '\u7cfb\u7edf\u914d\u7f6e\u66f4\u65b0',
  'monitor.start': '\u542f\u52a8\u76d1\u63a7',
  'monitor.stop': '\u505c\u6b62\u76d1\u63a7',
  'alarm.start_handle': '\u62a5\u8b66\u5f00\u59cb\u5904\u7406',
  'alarm.resolve': '\u62a5\u8b66\u5df2\u89e3\u51b3',
  'alarm.close': '\u62a5\u8b66\u5173\u95ed',
  'work_order.create': '\u5de5\u5355\u521b\u5efa',
  'work_order.assign': '\u5de5\u5355\u5206\u6d3e',
  'work_order.dispatch': '\u5de5\u5355\u901a\u77e5',
  'work_order.remind': '\u5de5\u5355\u50ac\u529e',
  'work_order.note': '\u5904\u7406\u5907\u6ce8',
  'work_order.update_status': '\u5de5\u5355\u72b6\u6001\u66f4\u65b0',
  'elevator_lifecycle.create': '\u751f\u547d\u5468\u671f\u521b\u5efa',
  'elevator_lifecycle.update': '\u751f\u547d\u5468\u671f\u66f4\u65b0',
  'elevator_lifecycle.delete': '\u751f\u547d\u5468\u671f\u5220\u9664',
}

const ACTOR_MODE_LABELS = {
  shared_token: '\u5171\u4eab\u4ee4\u724c',
  open_write: '\u5f00\u653e\u5199\u5165',
}

export const AUDIT_ACTION_OPTIONS = [
  { label: '\u5168\u90e8\u52a8\u4f5c', value: '' },
  { label: ACTION_LABELS['config.update'], value: 'config.update' },
  { label: ACTION_LABELS['monitor.start'], value: 'monitor.start' },
  { label: ACTION_LABELS['monitor.stop'], value: 'monitor.stop' },
  { label: ACTION_LABELS['alarm.start_handle'], value: 'alarm.start_handle' },
  { label: ACTION_LABELS['alarm.resolve'], value: 'alarm.resolve' },
  { label: ACTION_LABELS['alarm.close'], value: 'alarm.close' },
  { label: ACTION_LABELS['work_order.create'], value: 'work_order.create' },
  { label: ACTION_LABELS['work_order.assign'], value: 'work_order.assign' },
  { label: ACTION_LABELS['work_order.dispatch'], value: 'work_order.dispatch' },
  { label: ACTION_LABELS['work_order.remind'], value: 'work_order.remind' },
  { label: ACTION_LABELS['work_order.note'], value: 'work_order.note' },
  { label: ACTION_LABELS['work_order.update_status'], value: 'work_order.update_status' },
  { label: ACTION_LABELS['elevator_lifecycle.create'], value: 'elevator_lifecycle.create' },
  { label: ACTION_LABELS['elevator_lifecycle.update'], value: 'elevator_lifecycle.update' },
  { label: ACTION_LABELS['elevator_lifecycle.delete'], value: 'elevator_lifecycle.delete' },
]

export const AUDIT_RESOURCE_TYPE_OPTIONS = [
  { label: '\u5168\u90e8\u8d44\u6e90', value: '' },
  { label: '\u7cfb\u7edf\u914d\u7f6e', value: 'system_config' },
  { label: '\u7535\u68af', value: 'elevator' },
  { label: '\u62a5\u8b66', value: 'alarm' },
  { label: '\u5de5\u5355', value: 'work_order' },
  { label: '\u751f\u547d\u5468\u671f', value: 'elevator_lifecycle' },
]

export const AUDIT_DATE_PRESET_OPTIONS = DATE_PRESET_OPTIONS

function isValidTimeString(value) {
  return /^([01]\d|2[0-3]):[0-5]\d$/.test(String(value || '').trim())
}

function normalizeAuditFilterValue(value = '') {
  return String(value || '').trim()
}

function getResourceCodePrefix(resourceType = '') {
  const prefixes = {
    alarm: '告警编号',
    work_order: '工单编号',
    elevator_lifecycle: '生命周期编号',
    elevator: '电梯编号',
    system_config: '配置编号',
  }
  return prefixes[resourceType] || '资源编号'
}

export function formatAuditResourceIdentifier(value = '', resourceType = '') {
  return formatBusinessCode(value, getResourceCodePrefix(resourceType))
}

export function formatAuditResourceName(value = '', resourceType = '') {
  const prefix = resourceType === 'elevator'
    ? '电梯'
    : resourceType === 'alarm'
      ? '告警'
      : resourceType === 'work_order'
        ? '工单'
        : resourceType === 'elevator_lifecycle'
          ? '生命周期'
        : '资源'
  return formatEntityName(value, prefix)
}

export function normalizeAuditLogFilters(source = {}) {
  const normalizedDateRange = normalizeDateRange([source.start_date, source.end_date])
  return {
    action: normalizeAuditFilterValue(source.action),
    resource_type: normalizeAuditFilterValue(source.resource_type),
    resource_id: normalizeAuditFilterValue(source.resource_id),
    query: normalizeAuditFilterValue(source.query),
    start_date: normalizedDateRange[0] || '',
    end_date: normalizedDateRange[1] || '',
  }
}

export function buildAuditLogRouteQuery(source = {}) {
  const normalized = normalizeAuditLogFilters(source)
  const query = {}

  Object.entries(normalized).forEach(([key, value]) => {
    if (value) {
      query[key] = value
    }
  })

  return query
}

export function buildAlarmAuditRouteQuery(alarmId = '') {
  return buildAuditLogRouteQuery({
    resource_type: 'alarm',
    resource_id: alarmId,
  })
}

export function buildWorkOrderAuditRouteQuery(workOrder = {}) {
  return buildAuditLogRouteQuery({
    resource_type: 'work_order',
    resource_id: workOrder?.id || '',
  })
}

export function buildAuditDatePresetRange(presetKey = '', nowMs = Date.now()) {
  return buildDatePresetRange(presetKey, nowMs)
}

export function resolveAuditDatePreset(dateRange = [], nowMs = Date.now()) {
  return resolveDatePreset(dateRange, nowMs)
}

function getAuditTimestampMs(value = '') {
  if (!value) {
    return 0
  }
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? 0 : date.getTime()
}

function getWorkOrderEventStatus(event = {}) {
  const details = event.details || {}
  return details.to_status || details.status || ''
}

function getWorkOrderEventAssigneeName(event = {}) {
  const details = event.details || {}
  return details.to_assignee_name || details.assignee_name || ''
}

export function buildWorkOrderAuditGroups(events = []) {
  const groups = new Map()

  events.forEach((event = {}) => {
    if (event.resource_type !== 'work_order') {
      return
    }

    const resourceId = String(event.resource_id || '').trim()
    if (!resourceId) {
      return
    }

    const timestampMs = getAuditTimestampMs(event.timestamp)
    const existingGroup = groups.get(resourceId) || {
      resourceId,
      resourceName: formatAuditResourceName(event.resource_name || resourceId, 'work_order'),
      elevatorName: '',
      latestStatus: '',
      assigneeName: '',
      latestTimestamp: '',
      latestTimestampMs: 0,
      timelineItems: [],
    }

    const details = event.details || {}
    existingGroup.resourceName = existingGroup.resourceName || formatAuditResourceName(event.resource_name || resourceId, 'work_order')
    existingGroup.elevatorName = existingGroup.elevatorName || formatEntityName(details.elevator_name, '电梯')

    existingGroup.timelineItems.push({
      timestamp: event.timestamp || '',
      timestampMs,
      action: event.action || '',
      actionLabel: getAuditActionLabel(event.action || ''),
      tagType: getAuditActionTagType(event.action || ''),
      detailSummary: buildAuditDetailSummary(event),
    })

    if (timestampMs >= existingGroup.latestTimestampMs) {
      existingGroup.latestTimestamp = event.timestamp || ''
      existingGroup.latestTimestampMs = timestampMs
      existingGroup.latestStatus = getWorkOrderEventStatus(event)
      existingGroup.assigneeName = localizeFreeText(getWorkOrderEventAssigneeName(event), '责任人')
      existingGroup.elevatorName = formatEntityName(details.elevator_name, '电梯') || existingGroup.elevatorName || ''
      existingGroup.resourceName = formatAuditResourceName(event.resource_name || existingGroup.resourceName || resourceId, 'work_order')
    }

    groups.set(resourceId, existingGroup)
  })

  return Array.from(groups.values())
    .map((group) => ({
      ...group,
      timelineItems: [...group.timelineItems].sort((left, right) => left.timestampMs - right.timestampMs),
    }))
    .sort((left, right) => right.latestTimestampMs - left.latestTimestampMs)
}

export function getAuditActionLabel(action = '') {
  return ACTION_LABELS[action] || (hasLatinText(action) ? '操作记录' : action) || '-'
}

export function getAuditActionTagType(action = '') {
  if (action === 'monitor.stop' || action === 'work_order.remind') {
    return 'warning'
  }
  if (action === 'alarm.resolve' || action === 'alarm.close') {
    return 'success'
  }
  return 'info'
}

export function buildAuditActorSummary(event = {}) {
  const actor = event.actor || {}
  const modeLabel = ACTOR_MODE_LABELS[actor.mode] || '\u672a\u77e5\u6a21\u5f0f'
  const hostLabel = localizeFreeText(actor.client_host || '', '\u5ba2\u6237\u7aef') || '\u672a\u77e5\u6765\u6e90'
  const tokenLabel = actor.token_present ? '\u5df2\u643a\u5e26\u4ee4\u724c' : '\u672a\u643a\u5e26\u4ee4\u724c'
  return `${modeLabel}，${hostLabel}，${tokenLabel}`
}

export function buildAuditDetailSummary(event = {}) {
  const details = event.details || {}
  const parts = []

  if (Array.isArray(details.changed_fields) && details.changed_fields.length > 0) {
    parts.push(`\u53d8\u66f4\u5b57\u6bb5\uff1a${details.changed_fields.map(localizeFieldLabel).join('\u3001')}`)
  }
  if (Array.isArray(details.sensitive_fields) && details.sensitive_fields.length > 0) {
    parts.push(`\u542b\u654f\u611f\u5b57\u6bb5\uff1a${details.sensitive_fields.map(localizeFieldLabel).join('\u3001')}`)
  }
  if (details.note) {
    parts.push(`\u5907\u6ce8\uff1a${localizeFreeText(details.note, '现场备注')}`)
  }
  if (details.from_status || details.to_status) {
    parts.push(`\u72b6\u6001\uff1a${localizeStatusCode(details.from_status)} \u81f3 ${localizeStatusCode(details.to_status)}`)
  }
  if (details.from_assignee_name || details.to_assignee_name) {
    parts.push(`\u8d23\u4efb\u4eba\uff1a${localizeFreeText(details.from_assignee_name, '未分配')} \u81f3 ${localizeFreeText(details.to_assignee_name, '责任人')}`)
  }
  if (details.message_status || details.message_error || details.message_id) {
    const messageResult = details.message_error
      ? localizeStatusCode(details.message_error, '推送异常')
      : formatBusinessCode(details.message_id, '消息编号')
    parts.push(`\u6d88\u606f\u7ed3\u679c\uff1a${localizeStatusCode(details.message_status)}，${messageResult}`)
  }

  return parts.join('\uff1b') || '-'
}

export function formatAuditTimestamp(value = '') {
  if (!value) {
    return '-'
  }
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return value
  }
  return date.toLocaleString('zh-CN', { hour12: false })
}

export function validateWorkOrderReminderTime(value = '') {
  const normalized = String(value || '').trim()
  if (!normalized) {
    return true
  }
  return isValidTimeString(normalized)
}
