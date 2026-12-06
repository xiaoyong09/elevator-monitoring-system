import { describe, expect, it } from 'vitest'

import {
  buildAlarmEvidencePackageFilename,
  buildAlarmEvidencePackageUrl,
  getAlarmEventVideoStatus,
} from './alarmEvidence'

describe('alarm evidence helpers', () => {
  it('builds the evidence package url for one alarm', () => {
    const url = buildAlarmEvidencePackageUrl('alarm/1')

    expect(new URL(url).pathname).toBe('/api/alarms/alarm%2F1/evidence-package.zip')
  })

  it('builds a stable evidence package filename from alarm fields', () => {
    expect(buildAlarmEvidencePackageFilename({
      id: 'alarm-1',
      alarm_type: 'trap',
      occurred_at: '2026-05-09T12:34:56',
    })).toBe('告警编号543349-困人报警-20260509-123456-告警证据包.zip')
  })

  it('exposes retryable event-video failures to the alarm detail', () => {
    expect(getAlarmEventVideoStatus({
      extra_data: { event_video: { status: 'failed', reason: 'event_recording_frames_insufficient' } },
    })).toMatchObject({ label: '录像不可用', retryable: true })
  })
})
