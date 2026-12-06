export function normalizeRustEnginePreflight(payload) {
  if (!payload || typeof payload !== 'object') {
    return null
  }

  const snapshot = payload.snapshot && typeof payload.snapshot === 'object'
    ? {
        engineName: localizeEngineText(payload.snapshot.engine_name || payload.snapshot.engineName || ''),
        status: payload.snapshot.status || '',
        channelCount: payload.snapshot.channel_count ?? payload.snapshot.channelCount ?? 0,
        runningCount: payload.snapshot.running_count ?? payload.snapshot.runningCount ?? 0,
        channels: Array.isArray(payload.snapshot.channels)
          ? payload.snapshot.channels.map(normalizeRustEngineChannel)
          : [],
      }
    : null

  return {
    available: Boolean(payload.available),
    healthLabel: payload.health_label || payload.healthLabel || (payload.available ? '就绪' : '未接入'),
    summary: localizeEngineText(payload.summary || ''),
    binaryPath: payload.binary_path || payload.binaryPath || '',
    detail: localizeEngineText(payload.detail || ''),
    snapshot,
    suggestedActions: Array.isArray(payload.suggested_actions)
      ? payload.suggested_actions.map(localizeEngineAction)
      : Array.isArray(payload.suggestedActions)
        ? payload.suggestedActions.map(localizeEngineAction)
        : [],
  }
}

function localizeEngineText(value = '') {
  return String(value || '')
    .replaceAll('Rust', '高性能')
    .replaceAll('monitor-engine', '引擎程序')
    .replaceAll('Python', '现有')
    .replaceAll('高性能 监控引擎', '高性能监控引擎')
}

function localizeEngineAction(value = '') {
  const text = localizeEngineText(value)
  if (text.includes('ELEVATOR_MONITOR_RUST_ENGINE') || text.includes('引擎程序 可执行文件')) {
    return '设置引擎程序路径后重新自检'
  }
  return text
}

function normalizeRustEngineChannel(channel = {}) {
  return {
    elevatorId: channel.elevator_id || channel.elevatorId || '',
    elevatorName: channel.elevator_name || channel.elevatorName || '',
    state: channel.state || '',
    connected: Boolean(channel.connected),
    latestFrameAvailable: Boolean(channel.latest_frame_available ?? channel.latestFrameAvailable),
    framesProcessed: Number(channel.frames_processed ?? channel.framesProcessed ?? 0),
    readFailures: Number(channel.read_failures ?? channel.readFailures ?? 0),
    processIntervalMs: Number(channel.process_interval_ms ?? channel.processIntervalMs ?? 0),
    frameSkip: Number(channel.frame_skip ?? channel.frameSkip ?? 0),
    sourceMask: channel.source_mask || channel.sourceMask || '',
    streamScheme: channel.stream_scheme || channel.streamScheme || '',
    streamKind: channel.stream_kind || channel.streamKind || '',
    streamRuntimeSupport: Boolean(channel.stream_runtime_support ?? channel.streamRuntimeSupport),
    readinessLabel: localizeEngineText(channel.readiness_label || channel.readinessLabel || ''),
    readinessTone: channel.readiness_tone || channel.readinessTone || 'blue',
    nextAction: localizeEngineText(channel.next_action || channel.nextAction || ''),
  }
}

function getChannelStateLabel(state = '') {
  const normalized = String(state || '').trim().toLowerCase()
  const labels = {
    registered: '已登记',
    running: '运行中',
    stopped: '已停止',
    error: '异常',
  }
  return labels[normalized] || (normalized ? '待确认' : '未登记')
}

function getSchemeLabel(channel = {}) {
  const scheme = String(channel.streamScheme || '').toLowerCase()
  const kind = String(channel.streamKind || '').toLowerCase()
  if (scheme === 'rtsp' || kind === 'direct_rtsp') {
    return '本地视频流'
  }
  if (scheme === 'ezopen' || kind === 'vendor_cloud') {
    return '厂商云地址'
  }
  return '地址待确认'
}

function getSourceLabel(channel = {}) {
  const scheme = String(channel.streamScheme || '').toLowerCase()
  const kind = String(channel.streamKind || '').toLowerCase()
  if (scheme === 'rtsp' || kind === 'direct_rtsp') {
    return '已保存本地直连地址'
  }
  if (scheme === 'ezopen' || kind === 'vendor_cloud') {
    return '厂商云地址暂不直连'
  }
  return '需确认地址类型'
}

export function getRustEngineReadinessType(preflight) {
  if (!preflight) {
    return 'info'
  }

  if (preflight.available && preflight.healthLabel === '就绪') {
    return 'success'
  }

  return preflight.available ? 'info' : 'warning'
}

export function formatRustEnginePreflightSummary(preflight) {
  if (!preflight) {
    return '高性能监控引擎状态待获取。'
  }

  if (preflight.available) {
    return `${preflight.summary || '高性能监控引擎已响应'}，当前可作为后续视频通道迁移底座。`
  }

  return `${preflight.summary || '高性能监控引擎未接入'}，当前仍使用现有监控主链路。`
}

function getChannelHint(snapshot) {
  if (!snapshot) {
    return '等待自检快照'
  }

  return `当前运行 ${snapshot.runningCount ?? 0} 路`
}

export function buildRustEngineMetricTiles(preflight) {
  if (!preflight) {
    return [
      {
        label: '引擎状态',
        value: '待获取',
        hint: '等待自检结果',
        tone: 'blue',
      },
      {
        label: '通道契约',
        value: '-',
        hint: '尚未读取快照',
        tone: 'blue',
      },
      {
        label: '迁移阶段',
        value: '阶段一',
        hint: '自检与诊断桥接',
        tone: 'blue',
      },
    ]
  }

  const snapshot = preflight.snapshot
  const healthTone = preflight.available && preflight.healthLabel === '就绪'
    ? 'green'
    : preflight.available
      ? 'blue'
      : 'warning'

  return [
    {
      label: '引擎状态',
      value: preflight.healthLabel || (preflight.available ? '可用' : '未接入'),
      hint: preflight.summary || '状态待确认',
      tone: healthTone,
    },
    {
      label: '通道契约',
      value: snapshot ? `${snapshot.channelCount ?? 0} 路` : '-',
      hint: getChannelHint(snapshot),
      tone: 'blue',
    },
    {
      label: '迁移阶段',
      value: '阶段一',
      hint: '自检与诊断桥接',
      tone: 'blue',
    },
  ]
}

export function buildRustEnginePipelineSteps(preflight) {
  const available = Boolean(preflight?.available)
  const ready = available && preflight?.snapshot?.status === 'ready'
  const channelCount = Number(preflight?.snapshot?.channelCount || 0)
  const hasRegisteredChannels = ready && channelCount > 0

  return [
    {
      label: '自检程序',
      status: ready ? '就绪' : available ? '已响应' : '未接入',
      active: available,
      tone: ready ? 'green' : available ? 'blue' : 'warning',
    },
    {
      label: '后端桥接',
      status: available ? '已接入' : '等待路径',
      active: available,
      tone: available ? 'green' : 'warning',
    },
    {
      label: '通道注册',
      status: hasRegisteredChannels ? `已登记 ${channelCount} 路` : '下一阶段',
      active: hasRegisteredChannels,
      tone: hasRegisteredChannels ? 'green' : 'blue',
    },
    {
      label: '取流迁移',
      status: '待验证',
      active: false,
      tone: 'blue',
    },
  ]
}

export function normalizeRustEngineProbeResult(payload) {
  if (!payload || typeof payload !== 'object') {
    return null
  }

  const elapsedMs = Number(payload.elapsed_ms ?? payload.elapsedMs ?? 0)
  const frameWidth = Number(payload.frame_width ?? payload.frameWidth ?? 0)
  const frameHeight = Number(payload.frame_height ?? payload.frameHeight ?? 0)
  const status = String(payload.status || '')
  const firstFrameAvailable = Boolean(payload.first_frame_available ?? payload.firstFrameAvailable)

  return {
    elevatorId: payload.elevator_id || payload.elevatorId || '',
    elevatorName: payload.elevator_name || payload.elevatorName || '',
    status,
    tone: getProbeTone(status, firstFrameAvailable),
    summary: localizeEngineText(payload.summary || getProbeStateLabel(status, firstFrameAvailable)),
    nextAction: localizeEngineText(payload.next_action || payload.nextAction || '按现场取流情况继续处理'),
    elapsedLabel: `${Math.max(0, Math.round(elapsedMs))} 毫秒`,
    frameLabel: frameWidth > 0 && frameHeight > 0 ? `${frameWidth} × ${frameHeight}` : '未取得画面',
    stateLabel: getProbeStateLabel(status, firstFrameAvailable),
  }
}

function getProbeTone(status = '', firstFrameAvailable = false) {
  if (firstFrameAvailable || status === 'first_frame_ok') {
    return 'green'
  }
  if (status === 'probe_timeout' || status === 'probe_exception') {
    return 'danger'
  }
  return 'warning'
}

function getProbeStateLabel(status = '', firstFrameAvailable = false) {
  if (firstFrameAvailable || status === 'first_frame_ok') {
    return '首帧通过'
  }

  const labels = {
    stream_missing: '地址未配置',
    unsupported_scheme: '地址需调整',
    capture_not_open: '连接未打开',
    frame_read_failed: '未取到首帧',
    probe_timeout: '试跑超时',
    probe_exception: '试跑异常',
  }
  return labels[status] || '状态待确认'
}

export function buildRustEngineChannelRows(preflight) {
  const channels = Array.isArray(preflight?.snapshot?.channels)
    ? preflight.snapshot.channels
    : []

  return channels.map((channel, index) => ({
    id: channel.elevatorId || `channel-${index + 1}`,
    name: channel.elevatorName || `通道 ${index + 1}`,
    stateLabel: getChannelStateLabel(channel.state),
    readinessLabel: channel.readinessLabel || (channel.streamRuntimeSupport ? '可进入取流验证' : '地址需确认'),
    readinessTone: channel.readinessTone || (channel.streamRuntimeSupport ? 'green' : 'warning'),
    nextAction: channel.nextAction || (channel.streamRuntimeSupport ? '下一步可进行取流试跑' : '确认视频流地址是否可直连'),
    sourceMask: channel.sourceMask || '',
    sourceLabel: getSourceLabel(channel),
    schemeLabel: getSchemeLabel(channel),
  }))
}
