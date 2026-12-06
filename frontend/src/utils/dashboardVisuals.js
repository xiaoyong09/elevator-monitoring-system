const DAY_MS = 24 * 60 * 60 * 1000
const SHANGHAI_OFFSET_MS = 8 * 60 * 60 * 1000
const DEFAULT_CHANNEL_SLOT_COUNT = 8

const CLOSED_ALARM_STATUSES = new Set(['resolved', 'closed'])
const CLOSED_WORK_ORDER_STATUSES = new Set(['resolved', 'closed', 'cancelled'])

function toTimestampMs(value) {
  if (value instanceof Date) {
    const ms = value.getTime()
    return Number.isFinite(ms) ? ms : null
  }

  if (typeof value === 'number') {
    return Number.isFinite(value) ? value : null
  }

  if (typeof value === 'string' && value.trim()) {
    const ms = Date.parse(value)
    return Number.isFinite(ms) ? ms : null
  }

  return null
}

export function getShanghaiDayStartMs(value) {
  const ms = toTimestampMs(value)
  if (ms === null) {
    return null
  }

  const shiftedDate = new Date(ms + SHANGHAI_OFFSET_MS)
  return Date.UTC(
    shiftedDate.getUTCFullYear(),
    shiftedDate.getUTCMonth(),
    shiftedDate.getUTCDate(),
  ) - SHANGHAI_OFFSET_MS
}

function formatDayKey(dayStartMs) {
  return new Date(dayStartMs + SHANGHAI_OFFSET_MS).toISOString().slice(0, 10)
}

function formatDayLabel(dayStartMs, todayStartMs) {
  const offset = Math.round((todayStartMs - dayStartMs) / DAY_MS)
  if (offset === 0) {
    return '今日'
  }
  if (offset === 1) {
    return '昨日'
  }

  const shiftedDate = new Date(dayStartMs + SHANGHAI_OFFSET_MS)
  return `${String(shiftedDate.getUTCMonth() + 1).padStart(2, '0')}-${String(shiftedDate.getUTCDate()).padStart(2, '0')}`
}

function buildSevenDaySeries(nowMs) {
  const todayStartMs = getShanghaiDayStartMs(nowMs) ?? getShanghaiDayStartMs(Date.now())

  return Array.from({ length: 7 }, (_, index) => {
    const dayStartMs = todayStartMs - ((6 - index) * DAY_MS)
    return {
      date: formatDayKey(dayStartMs),
      label: formatDayLabel(dayStartMs, todayStartMs),
      dayStartMs,
      alarmCount: 0,
      pendingAlarmCount: 0,
      createdCount: 0,
      remindedCount: 0,
      resolvedCount: 0,
      totalActivity: 0,
    }
  })
}

function clampPercent(value) {
  return Math.max(0, Math.min(100, Math.round(Number(value) || 0)))
}

function normalizeStatus(value) {
  return String(value || '').trim().toLowerCase()
}

function countRunningElevators(elevators) {
  return elevators.filter((item) => Boolean(item?.is_online || item?.isOnline)).length
}

function getElevatorId(elevator = {}) {
  return String(elevator?.id || elevator?.elevator_id || elevator?.elevatorId || '').trim()
}

function getDiagnosticsForElevator(diagnosticsMap = {}, elevator = {}) {
  const elevatorId = getElevatorId(elevator)
  if (!elevatorId || !diagnosticsMap || typeof diagnosticsMap !== 'object') {
    return null
  }
  return diagnosticsMap[elevatorId] || null
}

function getChannelSlotTone({ elevator = null, diagnostics = null } = {}) {
  if (!elevator) {
    return 'blue'
  }
  if (!diagnostics) {
    return elevator?.is_online || elevator?.isOnline ? 'green' : 'amber'
  }
  if (diagnostics?.latestFrameAvailable) {
    return 'green'
  }
  if (diagnostics?.streamRuntimeSupport === false || diagnostics?.lastError) {
    return 'red'
  }
  if (diagnostics?.isConnected || diagnostics?.isRunning || elevator?.is_online || elevator?.isOnline) {
    return 'amber'
  }
  return 'amber'
}

function getChannelSlotLabel({ elevator = null, diagnostics = null, index = 0 } = {}) {
  if (!elevator) {
    return `待接入通道 ${index + 1}`
  }
  const name = String(elevator?.name || elevator?.id || `通道 ${index + 1}`)
  if (!diagnostics) {
    return elevator?.is_online || elevator?.isOnline ? `${name} 在线通道` : `${name} 离线通道`
  }
  if (diagnostics?.latestFrameAvailable) {
    return `${name} 首帧正常`
  }
  if (diagnostics?.streamRuntimeSupport === false) {
    return `${name} 流形态不受支持`
  }
  if (diagnostics?.lastError) {
    return `${name} 取流异常`
  }
  if (diagnostics?.isConnected) {
    return `${name} 已连接，等待首帧`
  }
  if (diagnostics?.isRunning || elevator?.is_online || elevator?.isOnline) {
    return `${name} 拉流待确认`
  }
  return `${name} 离线待机`
}

function buildChannelSlots(enrichedElevators, slotCount = DEFAULT_CHANNEL_SLOT_COUNT) {
  return Array.from({ length: slotCount }, (_, index) => {
    const item = enrichedElevators[index]
    if (item?.elevator) {
      const elevatorId = getElevatorId(item.elevator) || String(index)
      return {
        key: `channel-${elevatorId}`,
        label: getChannelSlotLabel({ ...item, index }),
        tone: getChannelSlotTone(item),
      }
    }
    return { key: `empty-${index}`, label: `待接入通道 ${index + 1}`, tone: 'blue' }
  })
}

function buildDeviceAccess(elevators = [], diagnosticsMap = {}) {
  const total = elevators.length
  const running = countRunningElevators(elevators)
  const enrichedElevators = elevators.map((elevator) => ({
    elevator,
    diagnostics: getDiagnosticsForElevator(diagnosticsMap, elevator),
  }))
  const diagnosticsReady = enrichedElevators.filter((item) => Boolean(item.diagnostics)).length
  const connected = enrichedElevators.filter((item) => Boolean(item.diagnostics?.isConnected)).length
  const latestFrameAvailable = enrichedElevators.filter((item) => Boolean(item.diagnostics?.latestFrameAvailable)).length
  const stateMismatch = enrichedElevators.filter((item) => {
    if (!item.diagnostics) {
      return false
    }
    const directoryOnline = Boolean(item.elevator?.is_online || item.elevator?.isOnline)
    const diagnosticsOnline = Boolean(item.diagnostics.isRunning || item.diagnostics.isConnected)
    return directoryOnline !== diagnosticsOnline
  }).length
  const unsupportedStreams = enrichedElevators.filter((item) => item.diagnostics?.streamRuntimeSupport === false).length
  const missingStreams = enrichedElevators.filter((item) => {
    const configuredUrl = item.elevator?.rtsp_url || item.elevator?.rtspUrl || item.diagnostics?.rtspUrl
    return !configuredUrl
  }).length
  const offline = Math.max(0, total - running)
  const pendingChannels = Math.max(0, DEFAULT_CHANNEL_SLOT_COUNT - total)
  const runningRate = total > 0 ? clampPercent((running / total) * 100) : 0

  return {
    total,
    running,
    diagnosticsReady,
    connected,
    latestFrameAvailable,
    stateMismatch,
    unsupportedStreams,
    missingStreams,
    offline,
    pendingChannels,
    runningRate,
    runningRateLabel: `${runningRate}%`,
    runningRatioLabel: `${running}/${total}`,
    runningArcDeg: Math.round((runningRate / 100) * 360),
    channelSlots: buildChannelSlots(enrichedElevators),
  }
}

export function buildSparklinePoints(values = [], {
  width = 240,
  height = 76,
  padding = 10,
} = {}) {
  const safeValues = Array.isArray(values) && values.length ? values.map((value) => Math.max(0, Number(value) || 0)) : [0, 0]
  const maxValue = Math.max(1, ...safeValues)
  const innerWidth = Math.max(1, width - (padding * 2))
  const innerHeight = Math.max(1, height - (padding * 2))
  const step = safeValues.length > 1 ? innerWidth / (safeValues.length - 1) : 0

  return safeValues.map((value, index) => {
    const x = Math.round(padding + (index * step))
    const y = Math.round((height - padding) - ((value / maxValue) * innerHeight))
    return `${x},${y}`
  }).join(' ')
}

function buildSparklineDots(values = [], {
  width = 240,
  height = 76,
  padding = 10,
} = {}) {
  const safeValues = Array.isArray(values) && values.length ? values.map((value) => Math.max(0, Number(value) || 0)) : [0, 0]
  const maxValue = Math.max(1, ...safeValues)
  const innerWidth = Math.max(1, width - (padding * 2))
  const innerHeight = Math.max(1, height - (padding * 2))
  const step = safeValues.length > 1 ? innerWidth / (safeValues.length - 1) : 0

  return safeValues.map((value, index) => ({
    x: Math.round(padding + (index * step)),
    y: Math.round((height - padding) - ((value / maxValue) * innerHeight)),
    value,
  }))
}

function buildAlarmHeat(alarms = [], nowMs = Date.now()) {
  const series = buildSevenDaySeries(nowMs)
  const seriesByDate = new Map(series.map((item) => [item.date, item]))

  alarms.forEach((alarm) => {
    const occurredDayStartMs = getShanghaiDayStartMs(alarm?.occurred_at || alarm?.created_at)
    if (occurredDayStartMs === null) {
      return
    }

    const item = seriesByDate.get(formatDayKey(occurredDayStartMs))
    if (!item) {
      return
    }

    item.alarmCount += 1
    if (!CLOSED_ALARM_STATUSES.has(normalizeStatus(alarm?.status))) {
      item.pendingAlarmCount += 1
    }
  })

  const maxDailyCount = Math.max(1, ...series.map((item) => item.alarmCount))
  const total7Days = series.reduce((total, item) => total + item.alarmCount, 0)
  const pendingCount = series.reduce((total, item) => total + item.pendingAlarmCount, 0)
  const peak = series.reduce((currentPeak, item) => {
    if (item.alarmCount > currentPeak.alarmCount) {
      return item
    }
    return currentPeak
  }, series[0])

  return {
    total7Days,
    todayCount: series.at(-1)?.alarmCount || 0,
    pendingCount,
    maxDailyCount,
    peakLabel: peak?.label || '-',
    series,
    sparklinePoints: buildSparklinePoints(series.map((item) => item.alarmCount)),
    sparklineDots: buildSparklineDots(series.map((item) => item.alarmCount)),
  }
}

function buildWorkOrderVisuals(workOrders = [], nowMs = Date.now()) {
  const series = buildSevenDaySeries(nowMs)
  const seriesByDate = new Map(series.map((item) => [item.date, item]))
  let closed = 0
  let overdue = 0

  workOrders.forEach((workOrder) => {
    const status = normalizeStatus(workOrder?.status)
    if (CLOSED_WORK_ORDER_STATUSES.has(status)) {
      closed += 1
    }
    if (workOrder?.is_overdue || workOrder?.isOverdue) {
      overdue += 1
    }

    const dayFields = [
      ['created_at', 'createdCount'],
      ['last_reminded_at', 'remindedCount'],
      ['resolved_at', 'resolvedCount'],
      ['closed_at', 'resolvedCount'],
    ]

    dayFields.forEach(([field, countKey]) => {
      const dayStartMs = getShanghaiDayStartMs(workOrder?.[field])
      if (dayStartMs === null) {
        return
      }
      const item = seriesByDate.get(formatDayKey(dayStartMs))
      if (item) {
        item[countKey] += 1
      }
    })
  })

  series.forEach((item) => {
    item.totalActivity = item.createdCount + item.remindedCount + item.resolvedCount
  })

  const total = workOrders.length
  const open = Math.max(0, total - closed)
  const closureRate = total > 0 ? clampPercent((closed / total) * 100) : 0
  const maxDailyTotal = Math.max(1, ...series.map((item) => item.totalActivity))

  return {
    loop: {
      total,
      closed,
      open,
      overdue,
      closureRate,
      closureRateLabel: `${closureRate}%`,
      closureArcDeg: Math.round((closureRate / 100) * 360),
    },
    flow: {
      series,
      maxDailyTotal,
      createdTotal: series.reduce((totalCount, item) => totalCount + item.createdCount, 0),
      resolvedTotal: series.reduce((totalCount, item) => totalCount + item.resolvedCount, 0),
      remindedTotal: series.reduce((totalCount, item) => totalCount + item.remindedCount, 0),
    },
  }
}

export function buildDashboardVisualMetrics({
  elevators = [],
  monitorDiagnosticsMap = {},
  alarms = [],
  workOrders = [],
  nowMs = Date.now(),
} = {}) {
  const safeElevators = Array.isArray(elevators) ? elevators : []
  const safeAlarms = Array.isArray(alarms) ? alarms : []
  const safeWorkOrders = Array.isArray(workOrders) ? workOrders : []
  const workOrderVisuals = buildWorkOrderVisuals(safeWorkOrders, nowMs)

  return {
    deviceAccess: buildDeviceAccess(safeElevators, monitorDiagnosticsMap),
    alarmHeat: buildAlarmHeat(safeAlarms, nowMs),
    workOrderLoop: workOrderVisuals.loop,
    workOrderFlow: workOrderVisuals.flow,
  }
}
