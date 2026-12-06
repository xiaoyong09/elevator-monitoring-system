const DELIVERY_TARGET_LABELS = {
  local_speaker: '本机扬声器',
  camera_speaker: '摄像机扬声器',
  none: '当前不可播报',
}

const CAMERA_STATUS_LABELS = {
  not_evaluated: '未评估',
  ready: '摄像机链路已就绪',
  delivered: '摄像机外放成功',
  delivery_failed: '摄像机外放失败',
  device_audio_disabled: '设备未声明音频能力',
  adapter_missing: '厂商语音适配器未接入',
  cloud_only_blocked: '云平台语音链路未接入',
  nvr_required: '当前型号需经硬盘录像机或厂商对讲链路',
  vendor_unknown: '未识别摄像头协议',
}

const CAMERA_ROUTE_LABELS = {
  not_selected: '未选择电梯',
  vendor_unknown: '待确认厂商协议',
  vendor_sdk_required: '厂商对讲链路',
  local_hikvision_compatible: '海康兼容局域网链路',
  cloud_platform_required: '云平台语音链路',
}

const CAMERA_PROTOCOL_LABELS = {
  isapi_sdk: '海康厂商接口',
  netsdk: '大华厂商接口',
  ezviz_open_platform: '萤石开放平台',
}

const CAMERA_DELIVERY_MODE_LABELS = {
  local_only: '仅本机扬声器',
  camera_talkback: '摄像头对讲外放',
  cloud_talkback: '云端语音对讲',
}

const CAMERA_IDENTIFICATION_SOURCE_LABELS = {
  not_selected: '未选择电梯',
  camera_vendor: '按人工填写厂商识别',
  camera_vendor_model: '按人工填写厂商和型号识别',
  rtsp_hint: '按视频流特征识别',
  unidentified: '未识别',
}

const TTS_PROVIDER_LABELS = {
  local: '本机语音',
  custom_http: '自定义 HTTP 音色',
}

const TTS_RENDER_STATUS_LABELS = {
  ready: '音色待生成',
  pending: '音色生成中',
  rendered: '音色已生成',
  failed: '音色生成失败',
  not_configured: '音色配置未完整',
}

const CAMERA_BLOCKED_STATUSES = new Set([
  'adapter_missing',
  'cloud_only_blocked',
  'device_audio_disabled',
  'nvr_required',
  'vendor_unknown',
])

function isMissingElevator(normalized) {
  return (
    normalized.cameraBlockedReason === 'not_selected' ||
    normalized.cameraRouteStrategy === 'not_selected'
  )
}

function normalizeString(value, fallback = '') {
  return typeof value === 'string' ? value : fallback
}

function normalizeArray(value) {
  return Array.isArray(value) ? value : []
}

function localizeVoiceText(value = '') {
  const text = String(value || '').trim()
  if (!text) {
    return ''
  }

  const exactMap = {
    hikvision_isapi_talkback: '海康厂商接口对讲',
    dahua_netsdk_talkback: '大华厂商接口对讲',
    local_speaker: '本机扬声器',
    camera_speaker: '摄像机扬声器',
    local_only: '仅本机扬声器',
    camera_talkback: '摄像头对讲外放',
    cloud_talkback: '云端语音对讲',
    camera_timeout: '摄像机响应超时',
    camera_delivery_blocked: '摄像机外放条件未满足',
    camera_delivery_failed: '摄像机外放失败',
    camera_delivery_ready: '摄像机语音链路已就绪',
    adapter_missing: '厂商语音适配器未接入',
    hikvision_isapi_talkback: '海康厂商接口对讲',
    dahua_netsdk_talkback: '大华厂商接口对讲',
    ezviz_open_platform_talkback: '萤石云语音链路',
    custom_http: '自定义 HTTP 音色',
    custom_http_rendered: '自定义音色已生成',
    custom_tts_endpoint_missing: '缺少自定义音色服务地址',
    custom_tts_api_key_missing: '缺少自定义音色密钥',
    custom_tts_voice_id_missing: '缺少自定义音色 ID',
    custom_tts_empty_audio: '自定义音色服务未返回音频',
    not_selected: '未选择电梯',
  }
  if (exactMap[text]) {
    return exactMap[text]
  }
  if (text.startsWith('missing_adapter:')) {
    return '未找到可用的摄像机对讲适配器'
  }
  if (text.startsWith('camera_audio_sent:')) {
    return '音频已下发'
  }
  if (text.startsWith('camera_audio_render_failed:')) {
    return '语音渲染失败'
  }
  if (text.startsWith('camera_delivery_exception:')) {
    return '摄像机对讲异常'
  }

  const replaced = text
    .replaceAll('NVR', '硬盘录像机')
    .replaceAll('NetSDK', '大华厂商接口')
    .replaceAll('ISAPI', '海康厂商接口')
    .replaceAll('SDK', '厂商接口')
    .replaceAll('RTSP', '视频流')
    .replaceAll('OpenID', '微信接收标识')
    .replaceAll('TTS', '语音合成')
    .replaceAll('hikvision_isapi_talkback', '海康厂商接口对讲')
    .replaceAll('dahua_netsdk_talkback', '大华厂商接口对讲')
    .replaceAll('ezviz_open_platform_talkback', '萤石云语音链路')
    .replaceAll('厂商 厂商接口', '厂商接口')

  if (/[A-Za-z]/.test(replaced)) {
    return '语音链路待确认'
  }
  return replaced
}

function localizeVoiceList(value) {
  return normalizeArray(value).map((item) => localizeVoiceText(item))
}

function normalizeObject(value) {
  return value && typeof value === 'object' && !Array.isArray(value) ? value : null
}

function pick(value, alternate, fallback) {
  if (value !== undefined && value !== null) {
    return value
  }
  if (alternate !== undefined && alternate !== null) {
    return alternate
  }
  return fallback
}

export function normalizeVoiceTestResult(payload) {
  if (!payload || typeof payload !== 'object') {
    return null
  }

  const normalized = {
    accepted: Boolean(payload.accepted),
    message: normalizeString(payload.message),
    testId: normalizeString(pick(payload.test_id, payload.testId, '')),
    testedAt: normalizeString(pick(payload.tested_at, payload.testedAt, '')),
    fieldResult: normalizeString(pick(payload.field_result, payload.fieldResult, '')),
    cameraBlockedReason: normalizeString(
      pick(payload.camera_blocked_reason, payload.cameraBlockedReason, ''),
    ),
    deliveryTarget: normalizeString(pick(payload.delivery_target, payload.deliveryTarget, 'none'), 'none'),
    deliverySummary: localizeVoiceText(normalizeString(pick(payload.delivery_summary, payload.deliverySummary, ''))),
    cameraVendor: normalizeString(pick(payload.camera_vendor, payload.cameraVendor, 'unknown'), 'unknown'),
    cameraVendorLabel: normalizeString(pick(payload.camera_vendor_label, payload.cameraVendorLabel, '未识别'), '未识别'),
    cameraModel: normalizeString(pick(payload.camera_model, payload.cameraModel, '')),
    cameraIdentificationSource: normalizeString(
      pick(payload.camera_identification_source, payload.cameraIdentificationSource, 'unidentified'),
      'unidentified',
    ),
    cameraDeclaresAudio: pick(payload.camera_declares_audio, payload.cameraDeclaresAudio, null),
    cameraDeliverySupported: Boolean(
      pick(payload.camera_delivery_supported, payload.cameraDeliverySupported, false),
    ),
    cameraDeliveryStatus: normalizeString(
      pick(payload.camera_delivery_status, payload.cameraDeliveryStatus, 'not_evaluated'),
      'not_evaluated',
    ),
    cameraRouteStrategy: normalizeString(
      pick(payload.camera_route_strategy, payload.cameraRouteStrategy, ''),
      '',
    ),
    cameraProtocolFamily: normalizeString(
      pick(payload.camera_protocol_family, payload.cameraProtocolFamily, ''),
      '',
    ),
    cameraDeliveryMode: normalizeString(
      pick(payload.camera_delivery_mode, payload.cameraDeliveryMode, 'local_only'),
      'local_only',
    ),
    cameraAdapterKey: localizeVoiceText(normalizeString(
      pick(payload.camera_adapter_key, payload.cameraAdapterKey, ''),
      '',
    )),
    cameraDeliveryMessage: localizeVoiceText(normalizeString(
      pick(payload.camera_delivery_message, payload.cameraDeliveryMessage, ''),
      '',
    )),
    cameraDeliveryBackend: localizeVoiceText(normalizeString(
      pick(payload.camera_delivery_backend, payload.cameraDeliveryBackend, ''),
      '',
    )),
    cameraRequiredPrerequisites: localizeVoiceList(
      pick(payload.camera_required_prerequisites, payload.cameraRequiredPrerequisites, []),
    ),
    cameraMissingRequirements: localizeVoiceList(
      pick(payload.camera_missing_requirements, payload.cameraMissingRequirements, []),
    ),
    cameraCapabilityMatrix: normalizeObject(
      pick(payload.camera_capability_matrix, payload.cameraCapabilityMatrix, null),
    ),
    suggestedActions: localizeVoiceList(pick(payload.suggested_actions, payload.suggestedActions, [])),
    runtimeAvailable: Boolean(pick(payload.runtime_available, payload.runtimeAvailable, false)),
    fallbackUsed: Boolean(pick(payload.fallback_used, payload.fallbackUsed, false)),
    ttsProvider: normalizeString(pick(payload.tts_provider, payload.ttsProvider, 'local'), 'local'),
    customTtsProvider: normalizeString(pick(payload.custom_tts_provider, payload.customTtsProvider, ''), ''),
    ttsVoiceId: normalizeString(pick(payload.tts_voice_id, payload.ttsVoiceId, ''), ''),
    ttsRenderStatus: normalizeString(pick(payload.tts_render_status, payload.ttsRenderStatus, ''), ''),
    ttsRenderMessage: localizeVoiceText(normalizeString(
      pick(payload.tts_render_message, payload.ttsRenderMessage, ''),
      '',
    )),
  }
  if (isMissingElevator(normalized)) {
    normalized.accepted = false
    normalized.deliveryTarget = 'none'
    normalized.cameraBlockedReason = 'not_selected'
  }
  return normalized
}

function buildBlockedToastMessage(normalized) {
  if (isMissingElevator(normalized)) {
    return '未选择电梯，无法验证摄像机外放；请先选择具体电梯后再测试'
  }
  if (normalized.cameraDeliveryStatus === 'vendor_unknown') {
    return '未识别摄像头厂商或对讲协议，请先补齐厂商、型号、RTSP/对讲协议信息后再验证摄像机外放'
  }
  if (normalized.cameraDeliveryStatus === 'nvr_required') {
    return '当前大华机型仍需硬盘录像机或厂商对讲链路，摄像机不会直接出声'
  }
  if (normalized.cameraDeliveryStatus === 'cloud_only_blocked') {
    return '当前萤石机型仍需云平台语音链路，摄像机不会直接出声'
  }
  if (normalized.cameraDeliveryStatus === 'adapter_missing') {
    return '当前厂商语音适配器未接入，摄像机不会直接出声'
  }
  if (normalized.cameraDeliveryStatus === 'device_audio_disabled') {
    return '当前设备未声明双向语音能力，摄像机不会直接出声'
  }
  return '当前电梯的摄像机语音链路仍不满足外放条件'
}

function resolveFieldResult(normalized) {
  if (normalized.fieldResult) {
    return normalized.fieldResult
  }
  if (normalized.deliveryTarget === 'camera_speaker' && normalized.cameraDeliveryStatus === 'delivered') {
    return 'camera_delivered'
  }
  if (
    isMissingElevator(normalized) ||
    CAMERA_BLOCKED_STATUSES.has(normalized.cameraDeliveryStatus) ||
    normalized.message === 'camera_delivery_blocked'
  ) {
    return 'camera_blocked'
  }
  if (normalized.deliveryTarget === 'local_speaker') {
    return normalized.fallbackUsed ? 'camera_failed_local_fallback' : 'local_speaker_only'
  }
  if (normalized.cameraDeliveryStatus === 'delivery_failed' || normalized.message === 'camera_delivery_failed') {
    return 'camera_failed'
  }
  if (normalized.cameraDeliveryStatus === 'ready' || normalized.message === 'camera_delivery_ready') {
    return 'camera_ready'
  }
  return 'not_executed'
}

function buildBlockReasonLabel(normalized, fieldResult) {
  if (fieldResult === 'camera_delivered' || fieldResult === 'camera_ready') {
    return '无'
  }
  if (fieldResult === 'local_speaker_only') {
    return normalized.cameraDeliveryStatus === 'not_evaluated' ? '未选择电梯' : '摄像机链路未执行'
  }
  if (fieldResult === 'camera_failed' || fieldResult === 'camera_failed_local_fallback') {
    return '投递失败'
  }
  if (normalized.cameraBlockedReason && normalized.cameraBlockedReason !== normalized.cameraDeliveryStatus) {
    return localizeVoiceText(normalized.cameraBlockedReason)
  }
  return CAMERA_STATUS_LABELS[normalized.cameraDeliveryStatus] || normalized.cameraDeliveryStatus || '未执行'
}

function buildFieldConclusion(normalized, fieldResult, blockReasonLabel, { preflight = false } = {}) {
  if (fieldResult === 'camera_delivered') {
    return '摄像机侧语音投递已成功，仍需现场确认设备外放声音。'
  }
  if (fieldResult === 'camera_ready') {
    return '摄像机外放链路已具备测试条件，点击测试后以本页结果和后台日志为准。'
  }
  if (fieldResult === 'local_speaker_only') {
    return preflight
      ? '未选择电梯时仅验证当前电脑扬声器，不代表摄像机外放成功。'
      : '本次只验证当前电脑扬声器，不代表摄像机外放成功。'
  }
  if (fieldResult === 'camera_failed_local_fallback') {
    return '摄像机外放失败；现场听到的是本机扬声器，不要记为摄像机外放成功。'
  }
  if (fieldResult === 'camera_failed') {
    return '已尝试摄像机外放但设备侧投递失败，现场不要记为摄像机播报成功。'
  }
  if (fieldResult === 'camera_blocked') {
    if (isMissingElevator(normalized)) {
      return '未选择电梯'
    }
    return `${blockReasonLabel}，摄像机不会出声。`
  }
  return '语音测试未执行，请先排除当前阻断后再做现场结论。'
}

function buildPlaybackLabels(normalized, fieldResult, { preflight = false } = {}) {
  if (fieldResult === 'camera_delivered') {
    return {
      resultTitle: '摄像机外放已执行',
      localPlaybackLabel: '未使用本机扬声器',
      cameraPlaybackLabel: '摄像机外放已投递',
    }
  }
  if (fieldResult === 'camera_ready') {
    return {
      resultTitle: '摄像机外放链路待测试',
      localPlaybackLabel: '将渲染测试语音',
      cameraPlaybackLabel: '点击后优先尝试摄像机外放',
    }
  }
  if (fieldResult === 'local_speaker_only') {
    return {
      resultTitle: preflight ? '本次将测试本机扬声器' : '本机扬声器测试已执行',
      localPlaybackLabel: preflight
        ? '将测试本机扬声器'
        : (normalized.accepted ? '本机扬声器已播放' : '本机扬声器未播放'),
      cameraPlaybackLabel: '未触发摄像机外放',
    }
  }
  if (fieldResult === 'camera_failed_local_fallback') {
    return {
      resultTitle: '摄像机外放失败，已回退本机',
      localPlaybackLabel: '已回退本机扬声器',
      cameraPlaybackLabel: '摄像机外放失败',
    }
  }
  if (fieldResult === 'camera_failed') {
    return {
      resultTitle: '摄像机外放失败',
      localPlaybackLabel: '未播放本机扬声器',
      cameraPlaybackLabel: '摄像机外放失败',
    }
  }
  if (fieldResult === 'camera_blocked') {
    return {
      resultTitle: '摄像机外放未执行',
      localPlaybackLabel: normalized.deliveryTarget === 'local_speaker' ? '仅本机扬声器可用' : '未播放本机扬声器',
      cameraPlaybackLabel: '摄像机外放被阻断',
    }
  }
  return {
    resultTitle: '语音测试未执行',
    localPlaybackLabel: '未播放本机扬声器',
    cameraPlaybackLabel: '未触发摄像机外放',
  }
}

function decorateVoiceCapability(normalized, options = {}) {
  const fieldResult = resolveFieldResult(normalized)
  const blockReasonLabel = buildBlockReasonLabel(normalized, fieldResult)
  const playbackLabels = buildPlaybackLabels(normalized, fieldResult, options)

  return {
    fieldResult,
    deliveryTargetLabel: DELIVERY_TARGET_LABELS[normalized.deliveryTarget] || normalized.deliveryTarget,
    cameraStatusLabel: CAMERA_STATUS_LABELS[normalized.cameraDeliveryStatus] || normalized.cameraDeliveryStatus,
    cameraRouteLabel: CAMERA_ROUTE_LABELS[normalized.cameraRouteStrategy] || normalized.cameraRouteStrategy,
    cameraProtocolLabel: CAMERA_PROTOCOL_LABELS[normalized.cameraProtocolFamily] || normalized.cameraProtocolFamily || '待评估',
    cameraDeliveryModeLabel: CAMERA_DELIVERY_MODE_LABELS[normalized.cameraDeliveryMode] || normalized.cameraDeliveryMode,
    ttsProviderLabel: TTS_PROVIDER_LABELS[normalized.ttsProvider] || normalized.ttsProvider || '本机语音',
    ttsRenderStatusLabel:
      normalized.ttsProvider === 'local'
        ? '基础语音'
        : (
          TTS_RENDER_STATUS_LABELS[normalized.ttsRenderStatus] ||
          normalized.ttsRenderStatus ||
          '未返回音色状态'
        ),
    cameraIdentificationSourceLabel:
      CAMERA_IDENTIFICATION_SOURCE_LABELS[normalized.cameraIdentificationSource] ||
      normalized.cameraIdentificationSource,
    blockReasonLabel,
    siteConclusion: buildFieldConclusion(normalized, fieldResult, blockReasonLabel, options),
    ...playbackLabels,
    showCapabilityCard: Boolean(
      normalized.deliverySummary ||
      normalized.cameraVendor !== 'unknown' ||
      normalized.cameraModel ||
      normalized.cameraDeclaresAudio !== null ||
      normalized.suggestedActions.length ||
      normalized.cameraRequiredPrerequisites.length ||
      normalized.cameraMissingRequirements.length ||
      normalized.ttsRenderStatus ||
      normalized.ttsVoiceId ||
      normalized.cameraCapabilityMatrix,
    ),
  }
}

export function buildVoiceTestFeedback(payload) {
  const normalized = normalizeVoiceTestResult(payload)
  if (!normalized) {
    return null
  }
  const capability = decorateVoiceCapability(normalized)
  const fieldResult = capability.fieldResult

  let toastLevel = 'warning'
  let toastMessage = normalized.message || '语音测试未完成'

  if (fieldResult === 'camera_delivered') {
    toastLevel = 'success'
    toastMessage = '摄像机侧语音播报已执行，请在现场确认设备外放声音'
  } else if (fieldResult === 'camera_failed_local_fallback') {
    toastMessage = '摄像机外放失败，已回退本机扬声器；不要记为摄像机外放成功'
  } else if (normalized.accepted && fieldResult === 'local_speaker_only') {
    toastLevel = 'success'
    toastMessage = '本机扬声器测试已在当前电脑执行'
  } else if (fieldResult === 'camera_blocked') {
    toastMessage = buildBlockedToastMessage(normalized)
  } else if (normalized.message === 'camera_delivery_failed') {
    toastMessage = '已尝试摄像机外放，但设备侧语音发送失败'
  } else if (normalized.message === 'voice_disabled') {
    toastMessage = '语音播报未启用，请先保存配置后再测试'
  } else if (normalized.message === 'voice_runtime_unavailable') {
    toastMessage = '当前电脑上的语音运行时不可用'
  } else if (normalized.message === 'voice_play_failed') {
    toastMessage = '已收到测试请求，但本机播放失败'
  }

  const bannerType = toastLevel === 'success' ? 'success' : 'warning'

  return {
    ...normalized,
    toastLevel,
    toastMessage,
    bannerType,
    ...capability,
  }
}

export function shouldBlockVoiceCameraTest(payload) {
  const normalized = normalizeVoiceTestResult(payload)
  if (!normalized) {
    return false
  }
  const messageCode = normalizeString(payload.messageCode || payload.message)
  return (
    isMissingElevator(normalized) ||
    (
      messageCode === 'camera_delivery_blocked' &&
      CAMERA_BLOCKED_STATUSES.has(normalized.cameraDeliveryStatus)
    )
  )
}

export function buildVoiceTestPreflight(payload) {
  const normalized = normalizeVoiceTestResult(payload)
  if (!normalized) {
    return null
  }

  const messageCode = normalizeString(payload.message)
  let bannerType = 'info'
  let title = '语音链路预检'
  let message = normalized.deliverySummary || '请先选择具体电梯并确认摄像机语音链路条件。'

  if (messageCode === 'voice_disabled') {
    bannerType = 'warning'
    title = '语音播报尚未启用'
    message = normalized.deliverySummary || '系统语音播报尚未启用，当前不会直接执行播报。'
  } else if (messageCode === 'voice_runtime_unavailable') {
    bannerType = 'warning'
    title = '当前电脑缺少语音运行时'
    message = normalized.deliverySummary || '当前电脑上的语音运行时不可用，暂时不能执行播报。'
  } else if (messageCode === 'camera_delivery_ready') {
    bannerType = 'info'
    title = '本次会优先尝试摄像机外放'
    message = normalized.deliverySummary || '已识别摄像机链路，点击测试后会优先尝试摄像机外放。'
  } else if (messageCode === 'camera_delivery_blocked' || isMissingElevator(normalized)) {
    bannerType = 'warning'
    title = isMissingElevator(normalized)
      ? '请先选择电梯'
      : normalized.cameraDeliveryStatus === 'vendor_unknown'
      ? '先补齐摄像头厂商或协议'
      : '当前不会直接从摄像机出声'
    message = normalized.deliverySummary || buildBlockedToastMessage(normalized)
  } else {
    message = normalized.deliverySummary || '当前不会执行摄像机外放；请先选择具体电梯或补齐链路条件。'
  }

  return {
    ...normalized,
    messageCode,
    bannerType,
    title,
    message,
    ...decorateVoiceCapability(normalized, { preflight: true }),
  }
}
