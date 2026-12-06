import { buildApiUrl } from './api'
import {
  formatBusinessCode,
  localizeFreeText,
  localizeStatusCode,
  sanitizeChineseFilenameSegment,
} from './chineseDisplay'

export function getAlarmEvidenceStatus(alarm) {
  if (alarm?.images?.length) {
    return {
      label: '查看截图',
      type: 'success',
      hasImage: true,
      reason: '',
    }
  }

  const reason = alarm?.extra_data?.snapshot_capture?.reason || ''
  if (reason) {
    return {
      label: '截图失败',
      type: 'danger',
      hasImage: false,
      reason: localizeStatusCode(reason, '截图失败'),
    }
  }

  return {
    label: '-',
    type: 'info',
    hasImage: false,
    reason: '',
  }
}

export function buildAlarmImageUrl(alarmId, imageIndex = 0) {
  return buildApiUrl(`/api/alarms/${alarmId}/images/${imageIndex}`)
}

export function buildAlarmEventVideoUrl(alarmId) {
  return buildApiUrl(`/api/alarms/${encodeURIComponent(String(alarmId || ''))}/event-video`)
}

export function getAlarmEventVideoStatus(alarm) {
  const video = alarm?.extra_data?.event_video || {}
  if (video.success && video.path) {
    return { label: '录像已就绪', type: 'success', retryable: false, reason: '' }
  }

  const status = String(video.status || '').toLowerCase()
  if (['pending', 'retry_requested', 'retry_queued', 'retry_scheduled'].includes(status)) {
    return { label: '录像处理中', type: 'warning', retryable: false, reason: video.reason || video.spool_reason || '' }
  }

  if (status === 'failed' || video.reason || video.spool_reason) {
    return {
      label: '录像不可用',
      type: 'danger',
      retryable: true,
      reason: video.reason || video.spool_reason || 'event_video_unavailable',
    }
  }

  return { label: '录像待生成', type: 'info', retryable: false, reason: '' }
}

function sanitizeEvidenceFilenameSegment(value, fallback = '告警') {
  return sanitizeChineseFilenameSegment(value, fallback)
}

function formatAlarmOccurredAtForFilename(value) {
  const text = String(value || '').trim()
  if (!text) {
    return ''
  }

  const match = text.match(/^(\d{4})-(\d{2})-(\d{2})[T\s](\d{2}):(\d{2}):(\d{2})/)
  if (match) {
    return `${match[1]}${match[2]}${match[3]}-${match[4]}${match[5]}${match[6]}`
  }

  return sanitizeEvidenceFilenameSegment(text, '')
}

export function buildAlarmEvidencePackageUrl(alarmId) {
  return buildApiUrl(`/api/alarms/${encodeURIComponent(String(alarmId || ''))}/evidence-package.zip`)
}

export function buildAlarmEvidencePackageFilename(alarm = {}) {
  const parts = [
    sanitizeEvidenceFilenameSegment(formatBusinessCode(alarm?.id, '告警编号'), '告警'),
    sanitizeEvidenceFilenameSegment(localizeStatusCode(alarm?.alarm_type, '类型'), '类型'),
    formatAlarmOccurredAtForFilename(alarm?.occurred_at),
  ].filter(Boolean)

  return `${parts.join('-')}-告警证据包.zip`
}
