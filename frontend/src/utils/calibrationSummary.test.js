import { describe, expect, it } from 'vitest'
import { normalizeCalibrationRecord } from './calibrationSummary'

describe('normalizeCalibrationRecord', () => {
  it('extracts changed fields from a persisted calibration record', () => {
    const result = normalizeCalibrationRecord({
      mode: 'auto',
      completed_at: '2026-04-16T08:30:00',
      sample_count: 12,
      sample_target: 30,
      duration_seconds: 10,
      config: {
        suspect_threshold: 180,
        tip_notification_time: 60,
        door_block_time: 60,
        door_stable_time: 3,
        door_variance_threshold: 760,
        flow_threshold: 0.58,
        consecutive_frames: 5,
      },
      previous_config: {
        suspect_threshold: 180,
        tip_notification_time: 60,
        door_block_time: 60,
        door_stable_time: 3,
        door_variance_threshold: 520,
        flow_threshold: 0.42,
        consecutive_frames: 5,
      },
    })

    expect(result.sampleCount).toBe(12)
    expect(result.sampleTarget).toBe(30)
    expect(result.durationSeconds).toBe(10)
    expect(result.changedFields).toEqual([
      {
        key: 'door_variance_threshold',
        label: '门方差阈值',
        unit: '',
        before: 520,
        after: 760,
      },
      {
        key: 'flow_threshold',
        label: '光流阈值',
        unit: '',
        before: 0.42,
        after: 0.58,
      },
    ])
  })

  it('normalizes door baseline retest status and reason labels', () => {
    const result = normalizeCalibrationRecord({
      mode: 'auto',
      completed_at: '2026-04-16T08:30:00',
      sample_count: 12,
      sample_target: 30,
      duration_seconds: 10,
      config: {
        suspect_threshold: 180,
        tip_notification_time: 60,
        door_block_time: 60,
        door_stable_time: 5,
        door_variance_threshold: 820,
        flow_threshold: 0.58,
        consecutive_frames: 5,
      },
      previous_config: {
        suspect_threshold: 180,
        tip_notification_time: 60,
        door_block_time: 60,
        door_stable_time: 3,
        door_variance_threshold: 640,
        flow_threshold: 0.58,
        consecutive_frames: 5,
      },
      door_baseline_required: true,
      door_baseline_status: 'pending',
      door_baseline_verified_at: '2026-04-16T08:40:00',
      door_baseline_note: '门缝区域已调整，待现场补测',
      door_baseline_pending_items: ['door_variance_threshold', 'door_roi'],
    })

    expect(result.doorBaseline.required).toBe(true)
    expect(result.doorBaseline.status).toBe('pending')
    expect(result.doorBaseline.statusLabel).toBe('待补测')
    expect(result.doorBaseline.note).toBe('门缝区域已调整，待现场补测')
    expect(result.doorBaseline.pendingLabels).toEqual(['门方差阈值', '门缝检测区标定区域'])
    expect(result.doorBaseline.verifiedAt).toBe('2026-04-16T08:40:00')
  })
})
