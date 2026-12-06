const FIELD_BLOCKER_ORDER = [
  'missing_assignee',
  'missing_calibration',
  'vendor_unknown',
]

const FIELD_BLOCKER_META = {
  missing_assignee: {
    label: '缺失责任人',
    actionLabel: '绑定责任人',
    defaultRoute: '/elevators',
    notice: '这些电梯还不能形成工单派发和现场响应闭环。',
  },
  missing_calibration: {
    label: '缺失自动校准',
    actionLabel: '打开校准页',
    defaultRoute: '/elevators',
    notice: '这些电梯还没有形成现场阈值和门状态基线。',
  },
  vendor_unknown: {
    label: '厂商未识别',
    actionLabel: '补厂商信息',
    defaultRoute: '/elevators',
    notice: '摄像机厂商未确认，语音外放和协议分流不能作为交付承诺。',
  },
}

function normalizeReadiness(source) {
  if (!source || typeof source !== 'object') {
    return null
  }

  return source.readiness && typeof source.readiness === 'object'
    ? source.readiness
    : source
}

function normalizeRoute(route, fallback = '/elevators') {
  const normalized = String(route || '').trim()
  if (!normalized || !normalized.startsWith('/') || normalized.startsWith('//')) {
    return fallback
  }
  return normalized
}

function normalizeCount(value) {
  const count = Number(value || 0)
  return Number.isFinite(count) && count > 0 ? count : 0
}

function buildFallbackItem(key, readiness) {
  const meta = FIELD_BLOCKER_META[key]
  const summary = readiness?.elevator_summary || {}
  const count = normalizeCount(summary?.[`${key}_count`])

  if (!meta || count <= 0) {
    return null
  }

  return {
    key,
    label: meta.label,
    count,
    message: meta.notice,
    affected_elevators: [],
    action: {
      label: meta.actionLabel,
      route: meta.defaultRoute,
    },
  }
}

function normalizeGateItem(item, readiness) {
  if (!item?.key) {
    return null
  }

  const fallback = buildFallbackItem(item.key, readiness)
  const meta = FIELD_BLOCKER_META[item.key] || {}
  const count = normalizeCount(item.count ?? fallback?.count)

  if (count <= 0) {
    return null
  }

  const affectedElevators = Array.isArray(item.affected_elevators)
    ? item.affected_elevators
    : []

  return {
    ...item,
    key: item.key,
    label: item.label || meta.label || '现场缺口',
    count,
    tone: item.tone || 'red',
    message: item.message || meta.notice || '补齐后才可继续现场交付。',
    affected_elevators: affectedElevators,
    action: {
      label: item.action?.label || meta.actionLabel || '去处理',
      route: normalizeRoute(item.action?.route || affectedElevators[0]?.target_route, meta.defaultRoute),
    },
  }
}

function getFieldBlockerItems(readiness) {
  const cardItems = Array.isArray(readiness?.release_blocker_card?.items)
    ? readiness.release_blocker_card.items
    : []
  const byKey = new Map(cardItems.map((item) => [item.key, item]))

  return FIELD_BLOCKER_ORDER
    .map((key) => normalizeGateItem(byKey.get(key) || buildFallbackItem(key, readiness), readiness))
    .filter(Boolean)
}

function buildSummaryText(items) {
  if (!items.length) {
    return '责任人、自动校准、厂商识别三类交付前置项已通过。'
  }

  return items.map((item) => `${item.label} ${item.count} 台`).join('、')
}

export function getDeploymentIssueRoute(item = {}) {
  const affectedElevators = Array.isArray(item.affected_elevators) ? item.affected_elevators : []
  return normalizeRoute(
    item.action?.route || affectedElevators[0]?.target_route,
    FIELD_BLOCKER_META[item.key]?.defaultRoute || '/elevators',
  )
}

export function getDeploymentGatePrimaryRoute(gate = {}) {
  return normalizeRoute(gate.primaryAction?.route, '/elevators')
}

export function buildDeploymentGate(source) {
  const readiness = normalizeReadiness(source)
  const card = readiness?.release_blocker_card || null
  const items = getFieldBlockerItems(readiness)
  const ready = Boolean(card?.ready || readiness?.overall_status === 'pass') && items.length === 0
  const blocked = !ready && items.length > 0
  const summaryText = card?.summary || buildSummaryText(items)

  return {
    ready,
    blocked,
    statusText: blocked ? '不可交付' : ready ? '可交付' : '待预检',
    title: blocked ? '现场交付已拦截' : card?.title || (ready ? '现场交付前置项已通过' : '等待交付预检'),
    summaryText,
    blockingNotice: blocked
      ? `当前存在 ${summaryText}。未补齐前不要确认交付，也不要承诺摄像机侧语音外放或协议分流。`
      : '当前未发现责任人、自动校准、厂商识别三类现场阻断项。',
    items,
    primaryAction: {
      label: card?.primary_action?.label || '打开设备管理',
      route: normalizeRoute(card?.primary_action?.route, '/elevators'),
    },
    readiness,
    card,
  }
}
