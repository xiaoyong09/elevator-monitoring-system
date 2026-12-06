const CONFIG_KEYS = [
  'suspect_threshold',
  'tip_notification_time',
  'door_block_time',
  'door_stable_time',
  'door_variance_threshold',
  'flow_threshold',
  'floor_display_stable_stop_seconds',
  'consecutive_frames',
  'door_cycle_window_seconds',
  'door_cycle_count_threshold',
  'door_cycle_cooldown',
  'motion_region_min_active_count',
  'evidence_short_window_seconds',
  'evidence_review_window_seconds',
  'ai_result_max_age_seconds',
]

const ROI_KEYS = [
  'type',
  'name',
  'x',
  'y',
  'width',
  'height',
  'frame_width',
  'frame_height',
]

function pickDefinedFields(source, keys) {
  return keys.reduce((result, key) => {
    if (source && source[key] !== undefined) {
      result[key] = source[key]
    }
    return result
  }, {})
}

export function buildElevatorConfigUpdatePayload({ config = {}, rois = [] } = {}) {
  return {
    config: pickDefinedFields(config, CONFIG_KEYS),
    rois: Array.isArray(rois)
      ? rois.map((roi) => pickDefinedFields(roi, ROI_KEYS))
      : [],
  }
}
