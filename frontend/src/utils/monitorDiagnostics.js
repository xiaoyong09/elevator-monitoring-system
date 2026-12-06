const ACTION_LABELS = {
  'start-monitor': '启动监控',
  'refresh-diagnostics': '刷新诊断',
  'view-diagnostics': '查看诊断',
  'view-config': '前往配置',
}

const DIAGNOSTIC_TEXT_LABELS = {
  'monitor not started': '监控未启动',
  'stream disconnected': '视频流已断开',
  'frame_read_failed': '读帧失败',
  'video stream open failed': '视频流打开失败',
  'monitor start failed: video stream open failed': '监控启动失败：视频流打开失败',
  'unable to start monitor: current url is not a directly supported video stream': '监控启动失败：当前地址不是可直接播放的视频流',
  'current url is not a directly supported video stream': '当前地址不是可直接播放的视频流',
  'switch to a direct rtsp:// url': '请切换为可直接访问的视频流地址',
  'verify the rtsp url': '确认视频流地址是否正确',
  'verify with vlc': '使用播放器确认视频源是否可播放',
  rtsp_url_missing: '视频流地址缺失',
  rtsp_connect_failed: '视频流连接失败',
  stream_reconnecting: '视频流正在重连',
  stale_stream: '实时画面已过期',
  frozen_frame_suspected: '画面疑似卡帧',
  latest_frame_unavailable: '最新画面不可用',
  stream_disconnected: '视频流已断开',
  streaming: '视频流正常',
  connected: '已连接',
  waiting_for_frame: '等待首帧',
  reconnecting: '正在重连',
  stale: '画面过期',
  frozen_suspected: '疑似卡帧',
  monitor_not_started: '监控未启动',
  frame_unavailable: '当前无可用画面',
  calibration_samples_insufficient: '校准采样帧不足，请保持监控运行并等待画面稳定后重试',
  calibration_runtime_error: '自动校准执行异常，请导出诊断并检查后端日志',
  calibration_persist_failed: '自动校准结果保存失败，请检查后端日志或数据库状态后重试',
  direct_rtsp: '直连 RTSP',
  detection_roi_missing: '检测区未配置',
  door_roi_missing: '门区未配置',
  mask_roi_missing: '遮挡区未配置',
  missing: '缺失',
  local_file: '本地文件',
  network_stream: '网络视频流',
  ezopen: '萤石云协议',
  vendor_cloud: '厂商云平台',
  rtsp: '视频流协议',
  hikvision: '海康威视',
  dahua: '大华',
  ezviz: '萤石',
}

const AI_VISION_STATUS_LABELS = {
  disabled: '未启用',
  unconfigured: '未配置模型',
  model_missing: '模型文件缺失',
  unsupported_backend: '推理后端不支持',
  skipped: '未触发复核',
  pending: '等待复核',
  queued: '排队复核',
  inferred: '已完成复核',
  error: '复核异常',
  inference_error: '人员识别异常，疑似困人预警暂停',
  expired: '识别结果过期，疑似困人预警暂停',
  not_started: '等待首次人员识别',
  reset: '等待重新确认人员',
}

const AI_VISION_STATE_LABELS = {
  unknown: '待确认',
  none: '未检出目标',
  person: '检出人员',
}

function normalizeAIVisionStatus(aiVision) {
  if (!aiVision || typeof aiVision !== 'object') {
    return null
  }

  return {
    enabled: Boolean(aiVision.enabled),
    backend: aiVision.backend || '',
    status: aiVision.status || '',
    state: aiVision.state || '',
    confidence: aiVision.confidence ?? null,
    targetCount: aiVision.target_count ?? aiVision.targetCount ?? 0,
    personCount: aiVision.person_count ?? aiVision.personCount ?? aiVision.target_count ?? aiVision.targetCount ?? 0,
    reviewedPersonCount: aiVision.reviewed_person_count ?? aiVision.reviewedPersonCount ?? null,
    countCandidate: aiVision.count_candidate ?? aiVision.countCandidate ?? null,
    countReviewPending: aiVision.count_review_pending ?? aiVision.countReviewPending ?? true,
    objectCount: aiVision.object_count ?? aiVision.objectCount ?? 0,
    objectLabels: Array.isArray(aiVision.object_labels)
      ? aiVision.object_labels
      : Array.isArray(aiVision.objectLabels)
        ? aiVision.objectLabels
        : [],
    maxDwellSeconds: aiVision.max_dwell_seconds ?? aiVision.maxDwellSeconds ?? null,
    detections: normalizeAIVisionDetections(aiVision.detections),
    inferenceMs: aiVision.inference_ms ?? aiVision.inferenceMs ?? null,
    modelLoaded: Boolean(aiVision.model_loaded ?? aiVision.modelLoaded),
    workerAlive: Boolean(aiVision.worker_alive ?? aiVision.workerAlive),
    lastError: aiVision.last_error || aiVision.lastError || '',
  }
}

function normalizeAIVisionDetections(detections) {
  if (!Array.isArray(detections)) {
    return []
  }

  return detections.map((item) => ({
    label: item?.label || '',
    confidence: item?.confidence ?? null,
    trackId: item?.track_id ?? item?.trackId ?? null,
    dwellSeconds: item?.dwell_seconds ?? item?.dwellSeconds ?? null,
  }))
}

export function formatAIVisionStatus(aiVision) {
  if (!aiVision) {
    return '未接入'
  }

  const status = AI_VISION_STATUS_LABELS[aiVision.status] || localizeDiagnosticText(aiVision.status)
  if (aiVision.lastError) {
    return `${status || '状态待确认'}：${localizeDiagnosticText(aiVision.lastError) || '请检查模型配置'}`
  }

  return status || '状态待确认'
}

export function formatAIVisionState(aiVision) {
  if (!aiVision) {
    return '-'
  }

  const state = AI_VISION_STATE_LABELS[aiVision.state] || localizeDiagnosticText(aiVision.state) || '待确认'
  if (aiVision.confidence === null || aiVision.confidence === undefined) {
    return state
  }

  return `${state}，置信度 ${(Number(aiVision.confidence) * 100).toFixed(0)}%`
}

export function formatAIVisionInference(aiVision) {
  if (!aiVision || aiVision.inferenceMs === null || aiVision.inferenceMs === undefined) {
    return '-'
  }

  return `${Number(aiVision.inferenceMs).toFixed(0)} 毫秒`
}

export function formatAIVisionTargets(aiVision) {
  if (!aiVision) {
    return '-'
  }

  const parts = []
  if (aiVision.reviewedPersonCount != null) {
    parts.push(`稳定估计 ${aiVision.reviewedPersonCount} 人${aiVision.countReviewPending ? '（人数变化待确认）' : '（可见人数，非精确总人数）'}`)
  }
  const personCount = Number(aiVision.personCount ?? aiVision.targetCount ?? 0)
  const objectCount = Number(aiVision.objectCount ?? 0)
  if (personCount > 0) {
    parts.push(`检出 ${personCount} 人（单帧原始值，可能误计或少计）`)
  }
  if (objectCount > 0) {
    const labels = Array.isArray(aiVision.objectLabels) && aiVision.objectLabels.length
      ? `（${aiVision.objectLabels.join('、')}）`
      : ''
    parts.push(`${objectCount} 件物品${labels}（诊断分类，不作有人证据）`)
  }
  return parts.length ? parts.join(' / ') : '未检出目标'
}

export function formatAIVisionTracking(aiVision) {
  if (!aiVision) {
    return '-'
  }

  const detections = Array.isArray(aiVision.detections) ? aiVision.detections : []
  const tracked = detections.find((item) => item.trackId !== null && item.trackId !== undefined)
  if (tracked) {
    const dwell = Number(tracked.dwellSeconds ?? 0)
    return `#${tracked.trackId} 停留 ${dwell.toFixed(1)} 秒`
  }
  if (aiVision.maxDwellSeconds !== null && aiVision.maxDwellSeconds !== undefined) {
    return `最长停留 ${Number(aiVision.maxDwellSeconds).toFixed(1)} 秒`
  }
  return '-'
}

export function localizeDiagnosticText(value = '') {
  const text = String(value || '').trim()
  if (!text) {
    return ''
  }
  if (DIAGNOSTIC_TEXT_LABELS[text]) {
    return DIAGNOSTIC_TEXT_LABELS[text]
  }

  const replaced = text
    .replaceAll('RTSP', '视频流')
    .replaceAll('rtsp', '视频流')
    .replaceAll('OpenCV', '视频解码组件')
    .replaceAll('SDK', '厂商接口')
    .replaceAll('diagnostics', '诊断信息')
    .replaceAll('ezopen', '萤石云协议')
    .replaceAll('video stream', '视频流')
    .replaceAll('stream', '视频流')
    .replaceAll('url', '地址')
    .replaceAll('ROI', '标定区域')
    .replaceAll('stream_state', '视频流状态')
    .replaceAll('last_error', '最近错误')
    .replaceAll('FPS', '帧率')
    .replaceAll('VLC', '播放器')
    .replace(/\bdoor\b/g, '门区')
    .replace(/\bdetection\b/g, '检测区')
    .replace(/\bmask\b/g, '遮挡区')
    .replace(/_/g, ' ')
    .replaceAll('视频流 连接', '视频流连接')
    .replaceAll('视频流 地址', '视频流地址')
    .replaceAll('视频流:// 地址', 'RTSP 地址')
    .replaceAll('视频流://', 'RTSP 地址')
    .replaceAll('的 视频流', '的视频流')
    .replaceAll('检查 视频流地址', '检查视频流地址')
    .replaceAll('用 播放器 验证', '用播放器验证')
    .replaceAll(' 播放器 ', '播放器')
    .replaceAll('视频流 disconnected', '视频流已断开')
    .replaceAll('frame read failed', '读帧失败')

  if (/[A-Za-z]/.test(replaced)) {
    return '状态待确认'
  }
  return replaced
}

function localizeMonitorErrorMessage(message, fallback = '监控操作失败') {
  const localized = localizeDiagnosticText(message)
  if (localized) {
    return localized
  }
  return localizeDiagnosticText(fallback) || '监控操作失败'
}

function resolveMonitorErrorMessage(detail, fallbackTitle) {
  const message = localizeMonitorErrorMessage(detail?.message, fallbackTitle)
  const codeMessage = localizeDiagnosticText(detail?.code)
  if (message === '状态待确认' && codeMessage) {
    return codeMessage
  }
  return message
}

function localizeDiagnosticList(items = []) {
  return (Array.isArray(items) ? items : []).map((item) => localizeDiagnosticText(item))
}

function normalizeText(value = '') {
  return String(value ?? '').trim()
}

function sameNormalizedText(left = '', right = '') {
  return normalizeText(left).toLowerCase() === normalizeText(right).toLowerCase()
}

function formatBooleanState(value, truthyLabel, falsyLabel, unknownLabel = '-') {
  if (value === null || value === undefined) {
    return unknownLabel
  }
  return value ? truthyLabel : falsyLabel
}

function formatStreamProtocol(diagnostics = {}) {
  const scheme = localizeDiagnosticText(diagnostics.streamUrlScheme) || ''
  const kind = localizeDiagnosticText(diagnostics.streamUrlKind) || ''
  return [scheme, kind].filter(Boolean).join(' · ') || '未返回'
}

function formatStreamRuntimeSupport(value) {
  if (value === null || value === undefined) {
    return '待确认'
  }
  return value ? '运行环境支持' : '运行环境不支持'
}

function getDirectoryOnlineLabel(elevator = {}) {
  return elevator?.is_online || elevator?.isOnline ? '在线' : '离线'
}

function getDiagnosticOnlineLabel(diagnostics = {}) {
  if (diagnostics?.isRunning) {
    return '运行中'
  }
  if (diagnostics?.isConnected) {
    return '已连接'
  }
  return '未运行'
}

function createAction(key, description = '') {
  return {
    key,
    label: ACTION_LABELS[key] || description || key,
    description,
  }
}

function normalizeMonitorDiagnostics(diagnostics) {
  if (!diagnostics || typeof diagnostics !== 'object') {
    return null
  }

  return {
    summary: diagnostics.summary || '',
    suggestedActions: Array.isArray(diagnostics.suggested_actions)
      ? diagnostics.suggested_actions
      : Array.isArray(diagnostics.suggestedActions)
        ? diagnostics.suggestedActions
        : [],
    lastError: diagnostics.last_error || diagnostics.lastError || '',
    latestFrameAvailable: Boolean(diagnostics.latest_frame_available ?? diagnostics.latestFrameAvailable),
    isRunning: Boolean(diagnostics.is_running ?? diagnostics.isRunning),
    isConnected: Boolean(diagnostics.is_connected ?? diagnostics.isConnected),
    readFailures: diagnostics.read_failures ?? diagnostics.readFailures ?? 0,
    fps: diagnostics.fps ?? 0,
    streamState: diagnostics.stream_state || diagnostics.streamState || '',
    lastFrameAgeSeconds: diagnostics.last_frame_age_seconds ?? diagnostics.lastFrameAgeSeconds ?? null,
    firstFrameReceived: Boolean(diagnostics.first_frame_received ?? diagnostics.firstFrameReceived),
    reconnectAttempts: diagnostics.reconnect_attempts ?? diagnostics.reconnectAttempts ?? 0,
    frozenFrameSuspected: Boolean(diagnostics.frozen_frame_suspected ?? diagnostics.frozenFrameSuspected),
    frameRepeatCount: diagnostics.frame_repeat_count ?? diagnostics.frameRepeatCount ?? 0,
    frameRepeatSeconds: diagnostics.frame_repeat_seconds ?? diagnostics.frameRepeatSeconds ?? 0,
    streamUrlScheme: diagnostics.stream_url_scheme || diagnostics.streamUrlScheme || '',
    streamUrlKind: diagnostics.stream_url_kind || diagnostics.streamUrlKind || '',
    streamVendorHint: diagnostics.stream_vendor_hint || diagnostics.streamVendorHint || '',
    streamRuntimeSupport: diagnostics.stream_runtime_support ?? diagnostics.streamRuntimeSupport ?? null,
    streamSelfCheckSummary: diagnostics.stream_self_check_summary || diagnostics.streamSelfCheckSummary || '',
    aiVision: normalizeAIVisionStatus(diagnostics.ai_vision || diagnostics.aiVision),
    doorway: diagnostics.doorway || null,
    failedClosure: diagnostics.failed_closure || diagnostics.failedClosure || null,
    runningEvidence: diagnostics.running_evidence || diagnostics.runningEvidence || null,
    safetyState: diagnostics.safety_state || diagnostics.safetyState || null,
    personContinuity: diagnostics.person_continuity || diagnostics.personContinuity || null,
    runningReadiness: diagnostics.running_readiness || diagnostics.runningReadiness || null,
  }
}

export function normalizeMonitorDiagnosticsPayload(payload) {
  if (!payload || typeof payload !== 'object') {
    return null
  }

  const normalizedDiagnostics = normalizeMonitorDiagnostics(payload)
  if (!normalizedDiagnostics) {
    return null
  }

  return {
    elevatorId: payload.elevator_id || payload.elevatorId || '',
    elevatorName: payload.elevator_name || payload.elevatorName || '',
    elevatorExists: Boolean(payload.elevator_exists ?? payload.elevatorExists),
    monitorPresent: Boolean(payload.monitor_present ?? payload.monitorPresent),
    isRunning: normalizedDiagnostics.isRunning,
    isConnected: normalizedDiagnostics.isConnected,
    latestFrameAvailable: normalizedDiagnostics.latestFrameAvailable,
    lastFrameAt: payload.last_frame_at || payload.lastFrameAt || '',
    lastFrameAgeSeconds: normalizedDiagnostics.lastFrameAgeSeconds,
    effectiveOnline: payload.effective_online ?? payload.effectiveOnline ?? null,
    lastError: normalizedDiagnostics.lastError,
    readFailures: normalizedDiagnostics.readFailures,
    fps: normalizedDiagnostics.fps,
    rtspUrl: payload.rtsp_url || payload.rtspUrl || '',
    summary: normalizedDiagnostics.summary,
    suggestedActions: normalizedDiagnostics.suggestedActions,
    streamState: normalizedDiagnostics.streamState,
    firstFrameReceived: normalizedDiagnostics.firstFrameReceived,
    reconnectAttempts: normalizedDiagnostics.reconnectAttempts,
    frozenFrameSuspected: normalizedDiagnostics.frozenFrameSuspected,
    frameRepeatCount: normalizedDiagnostics.frameRepeatCount,
    frameRepeatSeconds: normalizedDiagnostics.frameRepeatSeconds,
    streamUrlScheme: normalizedDiagnostics.streamUrlScheme,
    streamUrlKind: normalizedDiagnostics.streamUrlKind,
    streamVendorHint: normalizedDiagnostics.streamVendorHint,
    streamRuntimeSupport: normalizedDiagnostics.streamRuntimeSupport,
    streamSelfCheckSummary: normalizedDiagnostics.streamSelfCheckSummary,
    aiVision: normalizedDiagnostics.aiVision,
    doorway: normalizedDiagnostics.doorway,
    failedClosure: normalizedDiagnostics.failedClosure,
    runningEvidence: normalizedDiagnostics.runningEvidence,
    runningReadiness: normalizedDiagnostics.runningReadiness,
    safetyState: normalizedDiagnostics.safetyState,
    personContinuity: normalizedDiagnostics.personContinuity,
  }
}

function createUnknownHealthViewModel(options = {}) {
  const defaultActionKey = options.defaultAction || 'refresh-diagnostics'

  return {
    healthLevel: 'unknown',
    healthTitle: '状态待确认',
    healthSummary: '尚未获取现场诊断信息',
    blockingReason: '',
    evidenceReady: false,
    primaryAction: createAction(defaultActionKey),
    secondaryActions: [],
    suggestedActions: [],
    hasBlockingIssue: false,
  }
}

function toActionKey(actionText = '') {
  if (!actionText) {
    return 'view-diagnostics'
  }

  if (actionText.includes('启动监控')) {
    return 'start-monitor'
  }

  if (actionText.includes('刷新诊断')) {
    return 'refresh-diagnostics'
  }

  if (actionText.includes('配置') || actionText.includes('参数') || actionText.includes('ROI')) {
    return 'view-config'
  }

  if (actionText.includes('详情') || actionText.includes('诊断')) {
    return 'view-diagnostics'
  }

  return 'view-diagnostics'
}

function dedupeActions(actions) {
  const seen = new Set()

  return actions.filter((action) => {
    if (!action?.key || seen.has(action.key)) {
      return false
    }

    seen.add(action.key)
    return true
  })
}

export function deriveMonitorHealthViewModel(diagnostics, options = {}) {
  if (!diagnostics) {
    return createUnknownHealthViewModel(options)
  }

  const suggestedActions = Array.isArray(diagnostics.suggestedActions) ? diagnostics.suggestedActions : []
  const hasLastError = Boolean(diagnostics.lastError)
  const streamState = diagnostics.streamState || ''
  const waitingForFrame = streamState === 'waiting_for_frame'
  const reconnecting = streamState === 'reconnecting'
  const staleStream = streamState === 'stale'
  const frozenFrame = streamState === 'frozen_suspected' || Boolean(diagnostics.frozenFrameSuspected)
  const notStarted = !diagnostics.isRunning && !diagnostics.isConnected && !diagnostics.latestFrameAvailable && !hasLastError
  const shouldStartMonitor =
    suggestedActions.some((action) => action.includes('启动监控')) ||
    diagnostics.lastError === 'monitor not started' ||
    notStarted
  const frameUnavailableWhileConnected =
    Boolean(diagnostics.isRunning) &&
    Boolean(diagnostics.isConnected) &&
    !diagnostics.latestFrameAvailable &&
    !waitingForFrame
  const disconnectedWhileRunning =
    Boolean(diagnostics.isRunning) &&
    !diagnostics.isConnected &&
    !reconnecting
  const degradedReadState =
    Boolean(diagnostics.readFailures) || (Boolean(diagnostics.isRunning) && Number(diagnostics.fps ?? 0) <= 1)

  let healthLevel = 'attention'

  if (reconnecting || staleStream || hasLastError || disconnectedWhileRunning || frameUnavailableWhileConnected) {
    healthLevel = 'critical'
  } else if (frozenFrame) {
    healthLevel = 'attention'
  } else if (diagnostics.isRunning && diagnostics.isConnected && diagnostics.latestFrameAvailable) {
    healthLevel = 'healthy'
  } else if (!diagnostics.monitorPresent && !diagnostics.isRunning) {
    healthLevel = 'unknown'
  }

  if (
    healthLevel !== 'healthy' &&
    !hasLastError &&
    !reconnecting &&
    !staleStream &&
    degradedReadState &&
    !shouldStartMonitor &&
    !frameUnavailableWhileConnected &&
    !disconnectedWhileRunning
  ) {
    healthLevel = 'attention'
  }

  let healthTitle = '状态待确认'
  if (healthLevel === 'healthy') {
    healthTitle = '监控正常'
  } else if (healthLevel === 'attention') {
    if (shouldStartMonitor) {
      healthTitle = '等待启动监控'
    } else if (waitingForFrame) {
      healthTitle = '暂无可用画面/监控未产出首帧'
    } else if (frozenFrame) {
      healthTitle = '画面疑似卡帧'
    } else {
      healthTitle = '监控需要关注'
    }
  } else if (healthLevel === 'critical') {
    if (reconnecting) {
      healthTitle = '监控正在重连'
    } else if (staleStream) {
      healthTitle = '实时画面已过期'
    } else if (frameUnavailableWhileConnected) {
      healthTitle = '暂无可用画面/监控未产出首帧'
    } else {
      healthTitle = '监控异常'
    }
  }

  const blockingReason =
    diagnostics.lastError ||
    (reconnecting ? 'stream_reconnecting' : '') ||
    (staleStream ? 'stale_stream' : '') ||
    (frozenFrame ? 'frozen_frame_suspected' : '') ||
    (frameUnavailableWhileConnected ? 'latest_frame_unavailable' : '') ||
    (disconnectedWhileRunning ? 'stream_disconnected' : '') ||
    ''

  let primaryAction = createAction('refresh-diagnostics')

  if (healthLevel === 'unknown') {
    primaryAction = createAction(options.defaultAction || 'view-diagnostics')
  } else if (shouldStartMonitor) {
    primaryAction = createAction('start-monitor')
  } else if (healthLevel === 'critical' && !diagnostics.isConnected && !reconnecting) {
    primaryAction = createAction('view-diagnostics')
  } else if (healthLevel === 'critical' && !diagnostics.latestFrameAvailable) {
    primaryAction = createAction('refresh-diagnostics')
  }

  const secondaryActions = dedupeActions(
    suggestedActions.map((actionText) => createAction(toActionKey(actionText), localizeDiagnosticText(actionText))),
  ).filter((action) => action.key !== primaryAction.key)

  return {
    healthLevel,
    healthTitle,
    healthSummary: localizeDiagnosticText(diagnostics.summary) || healthTitle,
    blockingReason: localizeDiagnosticText(blockingReason),
    evidenceReady: Boolean(diagnostics.latestFrameAvailable),
    primaryAction,
    secondaryActions,
    suggestedActions: localizeDiagnosticList(suggestedActions),
    hasBlockingIssue: healthLevel === 'critical',
  }
}

function buildOfflineFactItems(diagnostics) {
  if (!diagnostics) {
    return [
      { label: '监控实例', value: '待诊断', hint: '等待接口返回', tone: 'blue' },
      { label: '取流连接', value: '待确认', hint: '刷新诊断', tone: 'blue' },
      { label: '最新画面', value: '不可用', hint: '无最近首帧', tone: 'red' },
    ]
  }

  return [
    {
      label: '监控实例',
      value: diagnostics.monitorPresent ? '已创建' : '未创建',
      hint: diagnostics.isRunning ? '进程运行中' : '未运行',
      tone: diagnostics.monitorPresent ? 'green' : 'amber',
    },
    {
      label: '取流连接',
      value: diagnostics.isConnected ? '已连接' : '未连接',
      hint: localizeDiagnosticText(diagnostics.streamState) || '等待取流',
      tone: diagnostics.isConnected ? 'green' : 'amber',
    },
    {
      label: '最新画面',
      value: diagnostics.latestFrameAvailable ? '可用' : '不可用',
      hint: diagnostics.latestFrameAvailable ? '可抓拍留档' : '待恢复',
      tone: diagnostics.latestFrameAvailable ? 'green' : 'red',
    },
  ]
}

function buildStreamStatusRows(diagnostics) {
  if (!diagnostics) {
    return [
      { label: '取流状态', value: '暂无诊断', tone: 'blue' },
      { label: '阻断原因', value: '待确认', tone: 'blue' },
      { label: '协议支持', value: '待确认', tone: 'blue' },
    ]
  }

  const issueText =
    localizeDiagnosticText(diagnostics.lastError) ||
    localizeDiagnosticText(diagnostics.streamSelfCheckSummary) ||
    (diagnostics.latestFrameAvailable ? '无明显阻断' : '待确认')
  const protocolText = formatStreamProtocol(diagnostics)
  const supportText = formatStreamRuntimeSupport(diagnostics.streamRuntimeSupport)

  return [
    {
      label: '取流状态',
      value: localizeDiagnosticText(diagnostics.streamState) || (diagnostics.isConnected ? '已连接' : '未连接'),
      tone: diagnostics.latestFrameAvailable ? 'green' : diagnostics.isConnected ? 'amber' : 'red',
    },
    {
      label: '阻断原因',
      value: issueText,
      tone: diagnostics.lastError ? 'red' : diagnostics.streamSelfCheckSummary ? 'amber' : 'green',
    },
    {
      label: '协议支持',
      value: protocolText === '未返回' ? supportText : `${protocolText} · ${supportText}`,
      tone: diagnostics.streamRuntimeSupport === false ? 'red' : diagnostics.streamRuntimeSupport ? 'green' : 'blue',
    },
  ]
}

function buildDeviceDifferenceHints(elevator = {}, diagnostics = null) {
  const hints = []
  const elevatorId = normalizeText(elevator?.id)
  const elevatorName = normalizeText(elevator?.name)

  if (!diagnostics) {
    hints.push('暂无最近诊断，先刷新诊断确认监控实例、取流连接和首帧状态。')
    if (!normalizeText(elevator?.rtsp_url || elevator?.rtspUrl)) {
      hints.push('设备台账未配置视频流地址，现场需要先补齐取流地址。')
    }
    return hints.slice(0, 4)
  }

  if (diagnostics.elevatorExists === false) {
    hints.push('诊断接口未找到该设备，请核对设备编号或后端台账同步。')
  }

  if (elevatorId && diagnostics.elevatorId && !sameNormalizedText(elevatorId, diagnostics.elevatorId)) {
    hints.push(`设备编号不一致：目录 ${elevatorId} / 诊断 ${diagnostics.elevatorId}`)
  }

  if (elevatorName && diagnostics.elevatorName && !sameNormalizedText(elevatorName, diagnostics.elevatorName)) {
    hints.push(`设备名称不一致：目录 ${elevatorName} / 诊断 ${diagnostics.elevatorName}`)
  }

  const directoryOnline = Boolean(elevator?.is_online || elevator?.isOnline)
  const diagnosticsOnline = Boolean(diagnostics.isRunning || diagnostics.isConnected)
  if (directoryOnline !== diagnosticsOnline) {
    hints.push(`在线状态不一致：目录${getDirectoryOnlineLabel(elevator)}，诊断${getDiagnosticOnlineLabel(diagnostics)}。`)
  }

  const directoryStreamUrl = normalizeText(elevator?.rtsp_url || elevator?.rtspUrl)
  if (!directoryStreamUrl && diagnostics.rtspUrl) {
    hints.push('诊断返回了取流地址，但设备台账未记录视频流地址。')
  } else if (directoryStreamUrl && !diagnostics.rtspUrl) {
    hints.push('设备台账已配置视频流地址，但诊断未返回实际取流地址。')
  } else if (!directoryStreamUrl && !diagnostics.rtspUrl) {
    hints.push('设备台账和诊断都未发现视频流地址。')
  }

  if (
    elevator?.camera_vendor &&
    diagnostics.streamVendorHint &&
    !sameNormalizedText(elevator.camera_vendor, diagnostics.streamVendorHint)
  ) {
    hints.push(`厂商提示不同：目录 ${elevator.camera_vendor} / 诊断 ${localizeDiagnosticText(diagnostics.streamVendorHint)}`)
  }

  if (diagnostics.streamRuntimeSupport === false) {
    hints.push('当前运行环境不支持该视频流形态，优先切换直连 RTSP 或补齐厂商适配。')
  }

  if (diagnostics.isConnected && !diagnostics.latestFrameAvailable) {
    hints.push('取流连接已建立但首帧不可用，需要检查解码、权限或摄像机输出。')
  }

  if (hints.length === 0) {
    hints.push('设备台账与最近诊断未发现明显差异，优先按取流状态继续排查。')
  }

  return hints.slice(0, 4)
}

function buildOfflineActionItems(healthModel) {
  const actions = dedupeActions([
    healthModel?.primaryAction,
    ...(Array.isArray(healthModel?.secondaryActions) ? healthModel.secondaryActions : []),
  ].filter(Boolean))

  if (actions.length > 0) {
    return actions.slice(0, 3)
  }

  return [createAction('refresh-diagnostics')]
}

function buildSuggestedActionTexts(healthModel) {
  const suggestedActions = Array.isArray(healthModel?.suggestedActions)
    ? healthModel.suggestedActions.filter(Boolean)
    : []

  if (suggestedActions.length > 0) {
    return suggestedActions.slice(0, 2)
  }

  const primaryLabel = healthModel?.primaryAction?.label || ACTION_LABELS['refresh-diagnostics']
  return [`${primaryLabel}后，复核监控实例、取流连接、首帧画面三项状态。`]
}

export function buildMonitorOfflineViewModel({
  elevator = null,
  diagnostics = null,
  health = null,
} = {}) {
  const resolvedHealth = health || deriveMonitorHealthViewModel(diagnostics, {
    defaultAction: elevator?.is_online || elevator?.isOnline ? 'refresh-diagnostics' : 'start-monitor',
  })
  const hasDiagnostics = Boolean(diagnostics)
  const healthLevel = resolvedHealth.healthLevel || 'unknown'
  const summary = hasDiagnostics
    ? resolvedHealth.healthSummary || resolvedHealth.healthTitle || '状态待确认'
    : '尚未获取最近诊断，先刷新诊断确认监控实例、取流连接和首帧状态。'
  const compactStreamLabel = hasDiagnostics
    ? `${formatBooleanState(diagnostics.isConnected, '已连接', '未连接')} · ${formatBooleanState(diagnostics.latestFrameAvailable, '首帧可用', '首帧不可用')}`
    : '等待最近诊断'

  return {
    hasDiagnostics,
    healthLevel,
    badgeLabel: hasDiagnostics ? '最近诊断' : '等待诊断',
    title: hasDiagnostics ? (resolvedHealth.healthTitle || '画面离线待确认') : '现场联调离线态',
    summary,
    compactStreamLabel,
    blockingReason: resolvedHealth.blockingReason || '',
    factItems: buildOfflineFactItems(diagnostics),
    streamRows: buildStreamStatusRows(diagnostics),
    suggestedActions: buildSuggestedActionTexts(resolvedHealth),
    actionItems: buildOfflineActionItems(resolvedHealth),
    differenceHints: buildDeviceDifferenceHints(elevator, diagnostics),
  }
}

export function buildMonitorDiagnosticsExportPayload(diagnostics, options = {}) {
  if (!diagnostics) {
    return null
  }

  return {
    exported_at: options.exportedAt || new Date().toISOString(),
    source: options.source || 'ui',
    diagnostics: {
      elevator_id: diagnostics.elevatorId || '',
      elevator_name: diagnostics.elevatorName || '',
      elevator_exists: Boolean(diagnostics.elevatorExists),
      monitor_present: Boolean(diagnostics.monitorPresent),
      is_running: Boolean(diagnostics.isRunning),
      is_connected: Boolean(diagnostics.isConnected),
      latest_frame_available: Boolean(diagnostics.latestFrameAvailable),
      effective_online: diagnostics.effectiveOnline ?? null,
      last_frame_at: diagnostics.lastFrameAt || '',
      last_frame_age_seconds: diagnostics.lastFrameAgeSeconds ?? null,
      last_error: diagnostics.lastError || '',
      read_failures: diagnostics.readFailures ?? 0,
      fps: diagnostics.fps ?? 0,
      rtsp_url: diagnostics.rtspUrl || '',
      summary: diagnostics.summary || '',
      suggested_actions: Array.isArray(diagnostics.suggestedActions) ? diagnostics.suggestedActions : [],
      stream_state: diagnostics.streamState || '',
      first_frame_received: Boolean(diagnostics.firstFrameReceived),
      reconnect_attempts: diagnostics.reconnectAttempts ?? 0,
      frozen_frame_suspected: Boolean(diagnostics.frozenFrameSuspected),
      frame_repeat_count: diagnostics.frameRepeatCount ?? 0,
      frame_repeat_seconds: diagnostics.frameRepeatSeconds ?? 0,
      stream_url_scheme: diagnostics.streamUrlScheme || '',
      stream_url_kind: diagnostics.streamUrlKind || '',
      stream_vendor_hint: diagnostics.streamVendorHint || '',
      stream_runtime_support: diagnostics.streamRuntimeSupport ?? null,
      stream_self_check_summary: diagnostics.streamSelfCheckSummary || '',
      running_evidence: diagnostics.runningEvidence || null,
      running_readiness: diagnostics.runningReadiness || null,
      safety_state: diagnostics.safetyState || null,
      person_continuity: diagnostics.personContinuity || null,
      ai_vision: diagnostics.aiVision
        ? {
            enabled: Boolean(diagnostics.aiVision.enabled),
            backend: diagnostics.aiVision.backend || '',
            status: diagnostics.aiVision.status || '',
            state: diagnostics.aiVision.state || '',
            confidence: diagnostics.aiVision.confidence ?? null,
            target_count: diagnostics.aiVision.targetCount ?? 0,
            person_count: diagnostics.aiVision.personCount ?? null,
            reviewed_person_count: diagnostics.aiVision.reviewedPersonCount ?? null,
            count_candidate: diagnostics.aiVision.countCandidate ?? null,
            count_review_pending: diagnostics.aiVision.countReviewPending ?? true,
            inference_ms: diagnostics.aiVision.inferenceMs ?? null,
            model_loaded: Boolean(diagnostics.aiVision.modelLoaded),
            worker_alive: Boolean(diagnostics.aiVision.workerAlive),
            last_error: diagnostics.aiVision.lastError || '',
          }
        : null,
    },
  }
}

export function buildMonitorDiagnosticsSummaryText(diagnostics) {
  if (!diagnostics) {
    return ''
  }

  const lines = [
    `电梯: ${diagnostics.elevatorName || '-'}`,
    `电梯编号: ${diagnostics.elevatorId || '-'}`,
    `诊断摘要: ${localizeDiagnosticText(diagnostics.summary) || '状态待确认'}`,
    `监控实例: ${diagnostics.monitorPresent ? '已创建' : '未创建'}`,
    `运行状态: ${diagnostics.isRunning ? '运行中' : '未运行'}`,
    `视频连接: ${diagnostics.isConnected ? '已连接' : '未连接'}`,
    `最新画面: ${diagnostics.latestFrameAvailable ? '可用' : '不可用'}`,
    `视频流状态: ${localizeDiagnosticText(diagnostics.streamState) || '-'}`,
    `最近错误: ${localizeDiagnosticText(diagnostics.lastError) || '-'}`,
    `读帧失败次数: ${diagnostics.readFailures ?? 0}`,
    `最后一帧年龄(秒): ${diagnostics.lastFrameAgeSeconds ?? '-'}`,
    `重连次数: ${diagnostics.reconnectAttempts ?? 0}`,
    `疑似画面冻结: ${diagnostics.frozenFrameSuspected ? '是' : '否'}`,
    `重复帧次数: ${diagnostics.frameRepeatCount ?? 0}`,
    `重复帧时长: ${diagnostics.frameRepeatSeconds ?? 0}`,
    `流地址协议: ${localizeDiagnosticText(diagnostics.streamUrlScheme) || '-'}`,
    `流地址类型: ${localizeDiagnosticText(diagnostics.streamUrlKind) || '-'}`,
    `厂商提示: ${localizeDiagnosticText(diagnostics.streamVendorHint) || '-'}`,
    `运行环境支持: ${
      diagnostics.streamRuntimeSupport === null
        ? '-'
        : diagnostics.streamRuntimeSupport
          ? '是'
          : '否'
    }`,
    `视频流自检: ${localizeDiagnosticText(diagnostics.streamSelfCheckSummary) || '-'}`,
    `帧率: ${diagnostics.fps ?? 0}`,
    `智能视觉复核: ${formatAIVisionStatus(diagnostics.aiVision)}`,
    `智能识别结果: ${formatAIVisionState(diagnostics.aiVision)}`,
    `智能推理耗时: ${formatAIVisionInference(diagnostics.aiVision)}`,
  ]

  if (diagnostics.suggestedActions?.length) {
    lines.push('建议动作:')
    diagnostics.suggestedActions.forEach((action, index) => {
      lines.push(`${index + 1}. ${localizeDiagnosticText(action)}`)
    })
  }

  return lines.join('\n')
}

function extractDetailPayload(errorLike) {
  if (errorLike?.response?.data?.detail && typeof errorLike.response.data.detail === 'object') {
    return errorLike.response.data.detail
  }

  if (errorLike?.detail && typeof errorLike.detail === 'object') {
    return errorLike.detail
  }

  if (errorLike && typeof errorLike === 'object' && errorLike.code && errorLike.message) {
    return errorLike
  }

  return null
}

export function extractMonitorErrorInfo(errorLike, fallbackTitle = '监控操作失败') {
  const detail = extractDetailPayload(errorLike)

  if (!detail) {
    return {
      title: fallbackTitle,
      code: '',
      message: localizeMonitorErrorMessage(errorLike?.message, '请求失败，请检查网络或服务状态'),
      diagnostics: null,
    }
  }

  return {
    title: fallbackTitle,
    code: detail.code || '',
    message: resolveMonitorErrorMessage(detail, fallbackTitle),
    diagnostics: normalizeMonitorDiagnostics(detail.diagnostics),
  }
}
