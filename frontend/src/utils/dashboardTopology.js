const CLOSED_ALARM_STATUSES = new Set(['resolved', 'closed'])
const CLOSED_WORK_ORDER_STATUSES = new Set(['resolved', 'closed', 'completed', 'cancelled'])

export function buildDashboardTopologyNodes({
  elevators = [],
  diagnosticsMap = {},
  alarms = [],
  workOrders = [],
} = {}) {
  return (Array.isArray(elevators) ? elevators : []).map((elevator) => {
    const elevatorId = String(elevator?.id || '').trim()
    const diagnostics = diagnosticsMap?.[elevatorId] || {}
    const alarmCount = countOpenAlarms(alarms, elevatorId)
    const openWorkOrderCount = countOpenWorkOrders(workOrders, elevatorId)
    const overdueWorkOrderCount = countOverdueWorkOrders(workOrders, elevatorId)
    const latestFrameAvailable = Boolean(diagnostics.latestFrameAvailable)
    const connected = Boolean(diagnostics.isConnected)
    const online = Boolean(elevator?.is_online || diagnostics.isRunning)
    const tone = getTopologyTone({
      alarmCount,
      overdueWorkOrderCount,
      latestFrameAvailable,
      connected,
      online,
    })

    return {
      id: elevatorId,
      name: String(elevator?.name || elevatorId || '未命名电梯'),
      location: String(elevator?.location || elevator?.building || elevator?.floor || '位置待补充'),
      tone,
      statusLabel: getTopologyStatusLabel({
        alarmCount,
        overdueWorkOrderCount,
        latestFrameAvailable,
        connected,
        online,
      }),
      signalPercent: getSignalPercent({ latestFrameAvailable, connected, online }),
      frameLabel: latestFrameAvailable ? '首帧正常' : '画面未接入',
      flowLabel: formatFlowLabel(diagnostics),
      alarmCount,
      openWorkOrderCount,
      overdueWorkOrderCount,
    }
  })
}

export function buildDashboardTopologySummary(nodes = []) {
  const safeNodes = Array.isArray(nodes) ? nodes : []
  const total = safeNodes.length
  const healthy = safeNodes.filter((node) => node.tone === 'green').length
  const risk = safeNodes.filter((node) => node.tone === 'red' || node.tone === 'amber').length
  const offline = safeNodes.filter((node) => node.tone === 'blue').length

  return {
    total,
    healthy,
    risk,
    offline,
    headline: total ? `${healthy}/${total} 路画面健康` : '等待设备接入',
    detail: total ? `${risk} 路需关注 · ${offline} 路离线` : '暂无拓扑节点',
  }
}

function countOpenAlarms(alarms = [], elevatorId = '') {
  return (Array.isArray(alarms) ? alarms : []).filter((alarm) => {
    const alarmElevatorId = String(alarm?.elevator_id || alarm?.elevatorId || '').trim()
    const status = String(alarm?.status || '').trim().toLowerCase()
    return alarmElevatorId === elevatorId && !CLOSED_ALARM_STATUSES.has(status)
  }).length
}

function countOpenWorkOrders(workOrders = [], elevatorId = '') {
  return (Array.isArray(workOrders) ? workOrders : []).filter((workOrder) => {
    const workOrderElevatorId = String(workOrder?.elevator_id || workOrder?.elevatorId || '').trim()
    const status = String(workOrder?.status || '').trim().toLowerCase()
    return workOrderElevatorId === elevatorId && !CLOSED_WORK_ORDER_STATUSES.has(status)
  }).length
}

function countOverdueWorkOrders(workOrders = [], elevatorId = '') {
  return (Array.isArray(workOrders) ? workOrders : []).filter((workOrder) => {
    const workOrderElevatorId = String(workOrder?.elevator_id || workOrder?.elevatorId || '').trim()
    const status = String(workOrder?.status || '').trim().toLowerCase()
    return workOrderElevatorId === elevatorId
      && !CLOSED_WORK_ORDER_STATUSES.has(status)
      && Boolean(workOrder?.is_overdue || workOrder?.isOverdue)
  }).length
}

function getTopologyTone({
  alarmCount = 0,
  overdueWorkOrderCount = 0,
  latestFrameAvailable = false,
  connected = false,
  online = false,
} = {}) {
  if (alarmCount > 0 || overdueWorkOrderCount > 0) {
    return 'red'
  }
  if (latestFrameAvailable) {
    return 'green'
  }
  if (connected || online) {
    return 'amber'
  }
  return 'blue'
}

function getTopologyStatusLabel({
  alarmCount = 0,
  overdueWorkOrderCount = 0,
  latestFrameAvailable = false,
  connected = false,
  online = false,
} = {}) {
  if (alarmCount > 0) {
    return '告警待处置'
  }
  if (overdueWorkOrderCount > 0) {
    return '工单已超时'
  }
  if (latestFrameAvailable) {
    return '画面在线'
  }
  if (connected || online) {
    return '拉流待确认'
  }
  return '离线待机'
}

function getSignalPercent({
  latestFrameAvailable = false,
  connected = false,
  online = false,
} = {}) {
  if (latestFrameAvailable) {
    return 100
  }
  if (connected) {
    return 72
  }
  if (online) {
    return 48
  }
  return 18
}

function formatFlowLabel(diagnostics = {}) {
  const fps = Number(diagnostics?.fps || 0)
  if (fps > 0) {
    return `${fps.toFixed(1)} 帧/秒`
  }
  if (diagnostics?.isConnected) {
    return '等待首帧'
  }
  return '等待取流'
}
