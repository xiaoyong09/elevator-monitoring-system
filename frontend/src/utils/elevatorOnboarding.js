const SUPPORTED_VENDORS = ['hikvision', 'dahua', 'ezviz']

const VENDOR_LABELS = {
  hikvision: '海康威视',
  dahua: '大华',
  ezviz: '萤石',
}

const REQUIRED_ROI_TYPES = ['door', 'detection', 'doorway']

const ROI_TYPE_LABELS = {
  door: '门区',
  detection: '检测区',
  doorway: '门槛区',
  mask: '遮挡区',
  floor_display: '楼层显示区',
  motion: '运动区',
}

const DRAFT_PROGRESS_META = {
  'basic-info': {
    label: '待录入',
    actionLabel: '开始接入',
  },
  connectivity: {
    label: '待联调',
    actionLabel: '继续接入',
  },
  snapshot: {
    label: '待首帧',
    actionLabel: '继续接入',
  },
  roi: {
    label: '待标定',
    actionLabel: '继续接入',
  },
  calibration: {
    label: '待校准',
    actionLabel: '继续接入',
  },
  preflight: {
    label: '待预检',
    actionLabel: '继续接入',
  },
  complete: {
    label: '已完成',
    actionLabel: '查看详情',
  },
}

function normalizeVendor(value) {
  const normalized = String(value || '').trim().toLowerCase()
  return SUPPORTED_VENDORS.includes(normalized) ? normalized : ''
}

export function getVendorLabel(vendor) {
  const normalized = normalizeVendor(vendor)
  return normalized ? VENDOR_LABELS[normalized] || normalized : '未识别'
}

export function deriveVendorCandidate({ currentVendor = '', diagnostics = null } = {}) {
  const normalizedCurrent = normalizeVendor(currentVendor)
  const normalizedHint = normalizeVendor(diagnostics?.streamVendorHint)
  const suggestedValue = normalizedHint && normalizedHint !== normalizedCurrent ? normalizedHint : ''
  const effectiveValue = normalizedCurrent || normalizedHint

  return {
    value: effectiveValue,
    label: effectiveValue ? getVendorLabel(effectiveValue) : '未识别',
    source: normalizedCurrent ? 'form' : normalizedHint ? 'diagnostics' : 'unknown',
    suggestedValue,
    suggestedLabel: suggestedValue ? getVendorLabel(suggestedValue) : '',
    canApply: Boolean(suggestedValue),
  }
}

export function getOnboardingRoiChecklist(rois = []) {
  const counts = (Array.isArray(rois) ? rois : []).reduce((result, roi) => {
    const key = String(roi?.type || '').trim()
    if (!key) {
      return result
    }

    result[key] = (result[key] || 0) + 1
    return result
  }, {
    door: 0,
    mask: 0,
    detection: 0,
    doorway: 0,
    floor_display: 0,
    motion: 0,
  })

  const missingTypes = REQUIRED_ROI_TYPES
    .filter((type) => !counts[type])
    .map((type) => ROI_TYPE_LABELS[type] || type)

  return {
    ready: missingTypes.length === 0,
    missingTypes,
    counts,
  }
}

export function hasUsableOnboardingFrame({
  diagnostics = null,
  snapshotLoaded = false,
} = {}) {
  return Boolean(diagnostics?.latestFrameAvailable || snapshotLoaded)
}

function createReadinessItem(key, title, status, message, blocking = false) {
  return {
    key,
    title,
    status,
    message,
    blocking,
  }
}

function normalizeCalibrationSource(calibrationSummary = null, elevator = null) {
  return calibrationSummary || elevator?.last_calibration || elevator?.lastCalibration || null
}

function requiresDoorBaseline(calibrationSource) {
  if (!calibrationSource || typeof calibrationSource !== 'object') {
    return false
  }

  if (calibrationSource.doorBaseline && typeof calibrationSource.doorBaseline === 'object') {
    return Boolean(calibrationSource.doorBaseline.required)
  }

  return Boolean(calibrationSource.door_baseline_required)
}

function buildProgressState(key, stepIndex, complete = false) {
  const meta = DRAFT_PROGRESS_META[key] || DRAFT_PROGRESS_META.connectivity
  return {
    key,
    stepIndex,
    label: meta.label,
    actionLabel: meta.actionLabel,
    complete,
  }
}

export function deriveDraftProgress({ elevator = null, assignee = null, calibrationSummary = null } = {}) {
  if (!elevator?.id) {
    return buildProgressState('basic-info', 0, false)
  }

  const rois = Array.isArray(elevator?.rois) ? elevator.rois : []
  const roiChecklist = getOnboardingRoiChecklist(rois)
  const calibrationSource = normalizeCalibrationSource(calibrationSummary, elevator)

  if (rois.length > 0 && !roiChecklist.ready) {
    return buildProgressState('roi', 3, false)
  }

  if (rois.length === 0 && !calibrationSource) {
    return buildProgressState('connectivity', 1, false)
  }

  if (!roiChecklist.ready) {
    return buildProgressState('roi', 3, false)
  }

  if (!calibrationSource || requiresDoorBaseline(calibrationSource)) {
    return buildProgressState('calibration', 4, false)
  }

  if (!assignee?.id || !assignee.wechat_openid) {
    return buildProgressState('preflight', 5, false)
  }

  return buildProgressState('complete', 6, true)
}

export function deriveResumeStep({
  preferredStep = null,
  elevator = null,
  diagnostics = null,
  calibrationSummary = null,
  assignee = null,
} = {}) {
  const draftProgress = deriveDraftProgress({ elevator, assignee, calibrationSummary })
  const hasElevator = Boolean(elevator?.id)

  let inferredStep = draftProgress.stepIndex
  const latestFrameAvailable = Boolean(diagnostics?.latestFrameAvailable)
  const isRunning = Boolean(diagnostics?.isRunning)

  if (hasElevator && diagnostics) {
    if (!isRunning) {
      inferredStep = Math.min(inferredStep, 1)
    } else if (!latestFrameAvailable) {
      inferredStep = 2
    } else if (inferredStep < 3) {
      inferredStep = 3
    }
  }

  if (preferredStep === undefined || preferredStep === null || preferredStep === '') {
    return inferredStep
  }

  const safePreferred = Math.max(0, Math.min(Number(preferredStep) || 0, 6))
  return Math.min(safePreferred, inferredStep)
}

export function buildResumeQuery({
  currentQuery = {},
  elevatorId = '',
  step = 0,
} = {}) {
  const nextQuery = { ...(currentQuery || {}) }
  delete nextQuery.id
  delete nextQuery.elevator_id
  delete nextQuery.step

  const normalizedElevatorId = String(elevatorId || '').trim()
  if (!normalizedElevatorId) {
    return nextQuery
  }

  nextQuery.elevator_id = normalizedElevatorId
  nextQuery.step = String(Math.max(0, Math.min(Number(step) || 0, 6)))
  return nextQuery
}

export function buildOnboardingReadiness({
  diagnostics = null,
  roiChecklist = null,
  calibrationSummary = null,
  voicePreflight = null,
  wechatStatus = null,
  assignee = null,
} = {}) {
  const items = []

  if (diagnostics?.latestFrameAvailable) {
    items.push(createReadinessItem('frame', '首帧抓拍', 'success', '已拿到可用画面'))
  } else {
    items.push(createReadinessItem('frame', '首帧抓拍', 'warning', '还没有拿到可用画面', true))
  }

  if (roiChecklist?.ready) {
    items.push(createReadinessItem('roi', '区域标定', 'success', '门区和检测区已完成标定'))
  } else {
    const missingTypes = Array.isArray(roiChecklist?.missingTypes) ? roiChecklist.missingTypes : REQUIRED_ROI_TYPES
    items.push(createReadinessItem('roi', '区域标定', 'warning', `仍缺少 ${missingTypes.join('、')} 区域`, true))
  }

  if (!calibrationSummary) {
    items.push(createReadinessItem('calibration', '自动校准', 'warning', '还没有执行自动校准', true))
  } else if (calibrationSummary.doorBaseline?.required) {
    items.push(createReadinessItem('calibration', '自动校准', 'warning', '自动校准已完成，但门状态基线仍待确认', true))
  } else {
    items.push(createReadinessItem('calibration', '自动校准', 'success', '参数与门状态基线已完成确认'))
  }

  if (!voicePreflight) {
    items.push(createReadinessItem('voice', '语音预检', 'warning', '还没有拉取语音预检结果'))
  } else if (voicePreflight.bannerType === 'warning' || voicePreflight.accepted === false) {
    items.push(createReadinessItem('voice', '语音预检', 'warning', voicePreflight.message || voicePreflight.title || '语音链路待确认'))
  } else {
    items.push(createReadinessItem('voice', '语音预检', 'success', voicePreflight.message || voicePreflight.title || '语音链路已通过'))
  }

  if (!wechatStatus) {
    items.push(createReadinessItem('wechat', '公众号预检', 'warning', '还没有读取公众号状态', true))
  } else if (!wechatStatus.configured) {
    items.push(createReadinessItem('wechat', '公众号预检', 'warning', '公众号模板消息尚未完成配置', true))
  } else if (wechatStatus.validation_status !== 'success') {
    items.push(createReadinessItem('wechat', '公众号预检', 'warning', wechatStatus.validation_error || '公众号消息链路还没有验证通过'))
  } else {
    items.push(createReadinessItem('wechat', '公众号预检', 'success', '公众号模板消息链路已验证'))
  }

  if (!assignee?.id) {
    items.push(createReadinessItem('wechat-openid', '责任人接收能力', 'warning', '还没有绑定责任人', true))
  } else if (!assignee.wechat_openid) {
    items.push(createReadinessItem('wechat-openid', '责任人接收能力', 'warning', '责任人未配置微信接收标识', true))
  } else {
    items.push(createReadinessItem('wechat-openid', '责任人接收能力', 'success', '责任人已具备公众号接收能力'))
  }

  const blockingKeys = items.filter((item) => item.blocking).map((item) => item.key)
  const warningKeys = items
    .filter((item) => item.status !== 'success' && !item.blocking)
    .map((item) => item.key)

  return {
    ready: blockingKeys.length === 0,
    items,
    blockingKeys,
    warningKeys,
  }
}
