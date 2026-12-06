const FIELD_META = [
  { key: 'suspect_threshold', label: '困人报警阈值', unit: '秒' },
  { key: 'tip_notification_time', label: '提示语音时间', unit: '秒' },
  { key: 'door_block_time', label: '挡门超时', unit: '秒' },
  { key: 'door_stable_time', label: '关门稳定时间', unit: '秒' },
  { key: 'door_variance_threshold', label: '门方差阈值', unit: '' },
  { key: 'flow_threshold', label: '光流阈值', unit: '' },
  { key: 'floor_display_stable_stop_seconds', label: '楼显判停时间', unit: '秒' },
  { key: 'consecutive_frames', label: '连续帧确认数', unit: '' },
  { key: 'door_cycle_window_seconds', label: '反复开关门窗口', unit: '秒' },
  { key: 'door_cycle_count_threshold', label: '反复开关门次数', unit: '次' },
  { key: 'door_cycle_cooldown', label: '反复开关门冷却', unit: '秒' },
]

const DOOR_BASELINE_STATUS_LABELS = {
  pending: '待补测',
  verified: '已补测',
}

const DOOR_BASELINE_PENDING_LABELS = {
  door_variance_threshold: '门方差阈值',
  door_stable_time: '关门稳定时间',
  door_roi: '门缝检测区标定区域',
}

function normalizeConfig(config) {
  return config && typeof config === 'object' ? { ...config } : {}
}

export function normalizeCalibrationRecord(payload) {
  if (!payload || typeof payload !== 'object') {
    return null
  }

  const config = normalizeConfig(payload.config)
  const previousConfig = normalizeConfig(payload.previous_config ?? payload.previousConfig)
  const changedFields = FIELD_META
    .filter(({ key }) => previousConfig[key] !== undefined && config[key] !== undefined && previousConfig[key] !== config[key])
    .map(({ key, label, unit }) => ({
      key,
      label,
      unit,
      before: previousConfig[key],
      after: config[key],
    }))
  const pendingItems = Array.isArray(payload.door_baseline_pending_items)
    ? payload.door_baseline_pending_items
    : []
  const doorBaselineStatus = payload.door_baseline_status || (
    payload.door_baseline_required ? 'pending' : 'verified'
  )

  return {
    mode: payload.mode || 'auto',
    completedAt: payload.completed_at || payload.completedAt || '',
    sampleCount: payload.sample_count ?? payload.sampleCount ?? 0,
    sampleTarget: payload.sample_target ?? payload.sampleTarget ?? 0,
    durationSeconds: payload.duration_seconds ?? payload.durationSeconds ?? 0,
    config,
    previousConfig,
    changedFields,
    doorBaseline: {
      required: Boolean(payload.door_baseline_required),
      status: doorBaselineStatus,
      statusLabel: DOOR_BASELINE_STATUS_LABELS[doorBaselineStatus] || doorBaselineStatus,
      verifiedAt: payload.door_baseline_verified_at || '',
      note: payload.door_baseline_note || '',
      pendingItems,
      pendingLabels: pendingItems.map((item) => DOOR_BASELINE_PENDING_LABELS[item] || item),
      referenceConfig: normalizeConfig(payload.door_baseline_reference_config),
      referenceRoi: payload.door_baseline_reference_roi && typeof payload.door_baseline_reference_roi === 'object'
        ? { ...payload.door_baseline_reference_roi }
        : null,
    },
  }
}

export function formatCalibrationTimestamp(value) {
  if (!value) {
    return ''
  }

  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return value
  }

  return date.toLocaleString('zh-CN')
}

export function formatCalibrationValue(value, unit = '') {
  if (value === undefined || value === null || value === '') {
    return '-'
  }

  return `${value}${unit}`
}
