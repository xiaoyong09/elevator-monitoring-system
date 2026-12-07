import { formatEntityName, localizeStatusCode } from './chineseDisplay'

const ALARM_TYPE_LABELS = {
  trap: '困人报警',
  door_block: '挡门报警',
  door_cycle: '反复开关门',
  ebike: '电动车入梯',
  offline: '设备离线',
  temperature: '温度异常',
  speed: '速度异常',
  other: '其他报警',
}

const ALARM_STATUS_LABELS = {
  pending: '待处理',
  handling: '处理中',
  resolved: '已解决',
  closed: '已关闭',
}

function toNumber(value, fallback = 0) {
  const numeric = Number(value)
  return Number.isFinite(numeric) ? numeric : fallback
}

export function getAlarmTypeLabel(type = '') {
  return ALARM_TYPE_LABELS[type] || localizeStatusCode(type, '其他报警')
}

export function getAlarmStatusLabel(status = '') {
  return ALARM_STATUS_LABELS[status] || localizeStatusCode(status)
}

export function getTrendBarWidth(total = 0, maxTotal = 0) {
  const safeTotal = Math.max(0, toNumber(total))
  const safeMax = Math.max(0, toNumber(maxTotal))
  if (safeTotal === 0 || safeMax === 0) {
    return '0%'
  }
  return `${Math.round((safeTotal / safeMax) * 100)}%`
}

export function normalizeAlarmTrendReport(report = {}) {
  const rawSummary = report?.summary || {}
  const series = Array.isArray(report?.series) ? report.series : []
  const byType = report?.by_type || {}
  const byStatus = report?.by_status || {}
  const topElevators = Array.isArray(report?.top_elevators) ? report.top_elevators.slice() : []

  const normalizedSeries = series.map((item) => ({
    date: item?.date || '',
    label: item?.label || item?.date || '-',
    total: toNumber(item?.total),
    pending: toNumber(item?.pending),
    handling: toNumber(item?.handling),
    resolved: toNumber(item?.resolved),
    closed: toNumber(item?.closed),
    byType: { ...(item?.by_type || {}) },
  }))

  const maxDailyTotal = normalizedSeries.reduce((max, item) => Math.max(max, item.total), 0) || 1

  const typeRows = Object.entries(byType)
    .map(([key, total]) => ({
      key,
      label: getAlarmTypeLabel(key),
      total: toNumber(total),
    }))
    .filter((item) => item.total > 0)
    .sort((left, right) => right.total - left.total || left.label.localeCompare(right.label, 'zh-CN'))

  const statusRows = Object.entries(byStatus)
    .map(([key, total]) => ({
      key,
      label: getAlarmStatusLabel(key),
      total: toNumber(total),
    }))
    .filter((item) => item.total > 0)
    .sort((left, right) => right.total - left.total || left.label.localeCompare(right.label, 'zh-CN'))

  const normalizedTopElevators = topElevators
    .map((item) => ({
      elevatorId: item?.elevator_id || '',
      elevatorName: formatEntityName(item?.elevator_name || item?.elevator_id, '电梯'),
      total: toNumber(item?.total),
    }))
    .sort((left, right) => right.total - left.total || left.elevatorName.localeCompare(right.elevatorName, 'zh-CN'))

  return {
    summary: {
      total: toNumber(rawSummary?.total),
      pending: toNumber(rawSummary?.pending),
      resolvedOrClosed: toNumber(rawSummary?.resolved_or_closed),
      averageDaily: toNumber(rawSummary?.average_daily),
      peakDay: {
        date: rawSummary?.peak_day?.date || '',
        label: rawSummary?.peak_day?.label || '-',
        total: toNumber(rawSummary?.peak_day?.total),
      },
    },
    series: normalizedSeries,
    maxDailyTotal,
    typeRows,
    statusRows,
    topElevators: normalizedTopElevators,
    appliedFilters: report?.applied_filters || {},
  }
}
