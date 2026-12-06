import { voiceJobStatus, voiceNetworkConclusion, voiceReasonLabel, voiceTransportFacts } from './voiceLab'

const DELIVERY_TARGET_LABELS = {
  camera_speaker: '摄像机外放',
  local_speaker: '本机扬声器',
  none: '未投递',
}

const CAMERA_STATUS_LABELS = {
  delivered: '投递成功',
  unconfirmed: '设备结果未确认',
  expired: '任务达到时限',
  cancelled: '任务已取消',
  delivery_failed: '投递失败',
  adapter_missing: '缺少对讲适配器',
  nvr_required: '需要硬盘录像机或厂商对讲链路',
  cloud_only_blocked: '仅支持云端对讲',
  device_audio_disabled: '设备未声明音频输入',
  vendor_unknown: '未识别摄像机厂商',
  not_evaluated: '未评估',
  ready: '链路已就绪',
}

const CAMERA_BACKEND_LABELS = {
  hikvision_isapi_talkback: '海康厂商接口对讲',
  dahua_netsdk_talkback: '大华厂商接口对讲',
}

const FALLBACK_LABELS = {
  local_fallback_played: '已回退本机扬声器',
  local_fallback_failed: '本机扬声器回退失败',
}

function normalizeVoiceDelivery(alarm) {
  const voiceDelivery = alarm?.extra_data?.voice_delivery
  if (!voiceDelivery || typeof voiceDelivery !== 'object') {
    return null
  }
  return voiceDelivery
}

function mapCameraMessage(message) {
  const text = String(message || '').trim()
  if (!text) {
    return ''
  }
  if (text === 'camera_timeout') {
    return '摄像机响应超时'
  }
  if (text.startsWith('camera_audio_sent:')) {
    const codec = text.split(':')[1] || ''
    return codec ? `音频已下发（${codec}）` : '音频已下发'
  }
  if (text.startsWith('missing_adapter:')) {
    return '未找到可用的摄像机对讲适配器'
  }
  if (text.startsWith('camera_audio_render_failed:')) {
    return '语音渲染失败'
  }
  if (text.startsWith('camera_delivery_exception:')) {
    return '摄像机对讲异常'
  }
  return text
}

function buildSummary(voiceDelivery) {
  const deliveryTarget = String(voiceDelivery.delivery_target || '')
  const cameraStatus = String(voiceDelivery.camera_delivery_status || '')
  const fallbackUsed = Boolean(voiceDelivery.fallback_used)
  if (cameraStatus === 'unconfirmed') return {summary:'设备结果未确认', tagType:'warning'}

  if (deliveryTarget === 'camera_speaker' && cameraStatus === 'delivered') {
    return {
      summary: '摄像机外放成功',
      tagType: 'success',
    }
  }

  if (deliveryTarget === 'local_speaker' && fallbackUsed) {
    return {
      summary: '摄像机外放失败，已回退本机扬声器',
      tagType: 'warning',
    }
  }

  if (deliveryTarget === 'local_speaker') {
    return {
      summary: '仅本机扬声器播放',
      tagType: 'warning',
    }
  }

  if (cameraStatus === 'delivery_failed') {
    return {
      summary: '语音投递失败',
      tagType: 'danger',
    }
  }

  if (cameraStatus) {
    return {
      summary: '摄像机链路阻断',
      tagType: 'info',
    }
  }

  return {
    summary: '-',
    tagType: 'info',
  }
}

function buildSiteConclusion(voiceDelivery, deliveryTarget, cameraStatus, fallbackUsed) {
  if (cameraStatus === 'unconfirmed') return '设备结果未确认，可能已有声音；不得据此自动重播，实际听感须人工确认。'
  if (deliveryTarget === 'camera_speaker' && cameraStatus === 'delivered') {
    return '摄像机侧语音投递成功，现场仍需确认设备外放声音。'
  }
  if (deliveryTarget === 'local_speaker' && fallbackUsed) {
    return '摄像机外放失败；现场听到的是本机扬声器，不要记为摄像机外放成功。'
  }
  if (deliveryTarget === 'local_speaker') {
    return '本次仅本机扬声器播放，不要记为摄像机外放成功。'
  }
  if (cameraStatus === 'delivery_failed') {
    return '摄像机外放投递失败，现场不要记为摄像机播报成功。'
  }
  if (cameraStatus && cameraStatus !== 'not_evaluated') {
    return '摄像机外放链路被阻断，现场摄像机不会出声。'
  }
  return '当前没有语音投递结果。'
}

export function getAlarmVoiceDeliveryStatus(alarm) {
  const voiceDelivery = normalizeVoiceDelivery(alarm)
  if (!voiceDelivery) {
    return {
      available: false,
      summary: '-',
      tagType: 'info',
      deliveryTargetLabel: '',
      cameraStatusLabel: '',
      backendLabel: '',
      fallbackLabel: '',
      detail: '',
    }
  }

  const summary = buildSummary(voiceDelivery)
  if (voiceDelivery.status && voiceDelivery.target) {
    const status = voiceDelivery.status
    const target = voiceDelivery.target
    const cameraDelivered = status === 'sent' && voiceDelivery.accepted === true && !voiceDelivery.response_uncertain
    return {
      available:true, summary:voiceJobStatus[status] || '语音结果待确认',
      tagType:cameraDelivered ? 'success' : status === 'failed' ? 'danger' : 'warning',
      cameraDelivered, localSpeakerOnly:target === 'local_speaker',
      deliveryTargetLabel:DELIVERY_TARGET_LABELS[target] || '-',
      cameraStatusLabel:voiceJobStatus[status] || '待确认',
      blockReasonLabel:voiceReasonLabel(voiceDelivery.status_reason), backendLabel:'语音调度', fallbackLabel:'',
      detail:voiceTransportFacts(voiceDelivery).map(fact => `${fact.label}：${fact.value}`).join('；'),
      siteConclusion:voiceNetworkConclusion(voiceDelivery),
    }
  }
  const deliveryTarget = String(voiceDelivery.delivery_target || '')
  const cameraStatus = String(voiceDelivery.camera_delivery_status || '')
  const backend = String(voiceDelivery.camera_delivery_backend || '')
  const fallbackMessage = String(voiceDelivery.fallback_message || '')
  const fallbackUsed = Boolean(voiceDelivery.fallback_used)
  const cameraDelivered = deliveryTarget === 'camera_speaker' && cameraStatus === 'delivered'
  const localSpeakerOnly = deliveryTarget === 'local_speaker'

  return {
    available: true,
    summary: summary.summary,
    tagType: summary.tagType,
    cameraDelivered,
    localSpeakerOnly,
    deliveryTargetLabel: DELIVERY_TARGET_LABELS[deliveryTarget] || deliveryTarget || '-',
    cameraStatusLabel: CAMERA_STATUS_LABELS[cameraStatus] || cameraStatus || '-',
    blockReasonLabel: CAMERA_STATUS_LABELS[cameraStatus] || cameraStatus || '-',
    backendLabel: CAMERA_BACKEND_LABELS[backend] || backend || '-',
    fallbackLabel: FALLBACK_LABELS[fallbackMessage] || fallbackMessage || '',
    detail: mapCameraMessage(voiceDelivery.camera_delivery_message),
    siteConclusion: buildSiteConclusion(voiceDelivery, deliveryTarget, cameraStatus, fallbackUsed),
  }
}

