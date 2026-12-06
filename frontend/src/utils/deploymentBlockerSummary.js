const FIELD_BLOCKER_ORDER = [
  'missing_assignee',
  'missing_calibration',
  'vendor_unknown',
]

const FIELD_BLOCKER_FALLBACKS = {
  missing_assignee: {
    label: '缺失责任人',
    countField: 'missing_assignee_count',
    message: '这些电梯还不能形成工单派发和现场响应闭环。',
    action: '请为每台目标电梯指定现场/项目责任人，确保工单派发和响应闭环。',
  },
  missing_calibration: {
    label: '缺失自动校准',
    countField: 'missing_calibration_count',
    message: '这些电梯还没有形成现场阈值和门状态基线。',
    action: '请逐台完成自动校准，保存校准快照，确认阈值和门状态基线。',
  },
  vendor_unknown: {
    label: '厂商未识别',
    countField: 'vendor_unknown_count',
    message: '摄像机厂商/型号未确认，语音外放和协议分流不能作为交付承诺。',
    action: '请补齐摄像机厂商、型号和音频能力信息；未确认前不要承诺摄像机侧语音外放或协议分流。',
  },
}

const CAMERA_VOICE_BOUNDARY =
  '当前不要承诺摄像机侧语音外放；本次语音结论只能按“本机/本地播报链路”说明，摄像机侧播放需在厂商识别、音频能力和适配链路验证后再纳入交付。'
const CAMERA_VOICE_READY_BOUNDARY =
  '摄像机侧语音外放仅可按已完成验证的厂商链路说明；未验证电梯不得扩展为现场交付承诺。'

function normalizeReadiness(source) {
  if (!source || typeof source !== 'object') {
    return null
  }
  return source.readiness && typeof source.readiness === 'object'
    ? source.readiness
    : source
}

function normalizeStartedAt(source, readiness) {
  return source?.started_at || readiness?.started_at || readiness?.generated_at || ''
}

function formatDateTime(value) {
  if (!value) {
    return ''
  }

  const date = new Date(value)
  if (!Number.isNaN(date.getTime())) {
    return date.toLocaleString('zh-CN', { hour12: false })
  }

  return String(value)
}

function formatElevatorName(elevator = {}) {
  const name = elevator.name || elevator.id || '未命名电梯'
  return elevator.location ? `${name}（${elevator.location}）` : name
}

function formatAffectedElevators(elevators = []) {
  if (!Array.isArray(elevators) || elevators.length === 0) {
    return '待现场清单确认'
  }

  return elevators.map(formatElevatorName).join('；')
}

function buildFallbackItem(key, readiness) {
  const fallback = FIELD_BLOCKER_FALLBACKS[key]
  const summary = readiness?.elevator_summary || {}
  const count = Number(summary[fallback.countField] || 0)
  if (count <= 0) {
    return null
  }

  return {
    key,
    label: fallback.label,
    count,
    message: fallback.message,
    affected_elevators: [],
  }
}

function getFieldBlockerItems(readiness) {
  const items = Array.isArray(readiness?.release_blocker_card?.items)
    ? readiness.release_blocker_card.items
    : []
  const byKey = new Map(items.map((item) => [item.key, item]))

  return FIELD_BLOCKER_ORDER
    .map((key) => byKey.get(key) || buildFallbackItem(key, readiness))
    .filter(Boolean)
}

function findReadinessCheck(readiness, key) {
  return Array.isArray(readiness?.checks)
    ? readiness.checks.find((item) => item.key === key)
    : null
}

function shouldHoldCameraVoicePromise(readiness, items) {
  const hasUnknownVendor = items.some((item) => item.key === 'vendor_unknown' && Number(item.count || 0) > 0)
  const voiceDeliveryCheck = findReadinessCheck(readiness, 'voice_delivery')
  return hasUnknownVendor || (voiceDeliveryCheck && voiceDeliveryCheck.status !== 'pass')
}

export function buildDeploymentBlockerSummary(source) {
  const readiness = normalizeReadiness(source)
  const card = readiness?.release_blocker_card
  if (!readiness || !card) {
    return ''
  }

  const title = card.title || '发布阻断摘要'
  const startedAt = formatDateTime(normalizeStartedAt(source, readiness))
  const items = getFieldBlockerItems(readiness)
  const summary = card.summary || items.map((item) => `${item.label} ${item.count} 台`).join('、')
  const blocked = items.length > 0 || readiness.overall_status === 'fail' || card.ready === false
  const resultLabel = blocked ? '不可交付' : '可交付'
  const lines = [
    `【${title}】`,
  ]

  if (startedAt) {
    lines.push(`预检时间：${startedAt}`)
  }

  if (items.length === 0) {
    lines.push(`结论：${resultLabel}。当前未发现责任人、自动校准、厂商识别三类现场缺口。`)
  } else {
    lines.push(`结论：${resultLabel}。现场交付前需先补齐以下缺口：${summary}。未补齐前请勿现场交付。`)
  }

  lines.push('', '阻断项：')

  if (items.length === 0) {
    lines.push('1. 当前未发现现场发布阻断项。')
  } else {
    items.forEach((item, index) => {
      const fallback = FIELD_BLOCKER_FALLBACKS[item.key] || {}
      const label = item.label || fallback.label || '现场缺口'
      const count = Number(item.count || 0)
      const message = item.message || fallback.message || '需现场补齐后再进入发布。'
      const action = fallback.action || item.action?.label || '请按现场清单补齐后复测。'

      lines.push(
        `${index + 1}. ${label}：${count} 台`,
        `   影响：${message}`,
        `   涉及：${formatAffectedElevators(item.affected_elevators)}`,
        `   建议动作：${action}`,
      )
    })
  }

  lines.push(
    '',
    `语音边界：${shouldHoldCameraVoicePromise(readiness, items) ? CAMERA_VOICE_BOUNDARY : CAMERA_VOICE_READY_BOUNDARY}`,
  )

  return lines.join('\n')
}

export function buildDeploymentBlockerFilename(now = new Date()) {
  const date = now instanceof Date && !Number.isNaN(now.getTime()) ? now : new Date()
  const pad = (value) => String(value).padStart(2, '0')
  const stamp = [
    date.getFullYear(),
    pad(date.getMonth() + 1),
    pad(date.getDate()),
    '-',
    pad(date.getHours()),
    pad(date.getMinutes()),
  ].join('')

  return `发布阻断摘要-${stamp}.txt`
}
