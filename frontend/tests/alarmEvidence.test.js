import { describe, expect, it } from 'vitest'

import { buildAlarmImageUrl, getAlarmEvidenceStatus } from '../src/utils/alarmEvidence'

describe('alarm evidence helpers', () => {
  it('marks alarms with saved images as viewable', () => {
    const status = getAlarmEvidenceStatus({
      id: 'alarm-1',
      images: ['logs/alarms/a.jpg'],
      extra_data: {},
    })

    expect(status.hasImage).toBe(true)
    expect(status.label).toBe('查看截图')
  })

  it('marks alarms with capture failure metadata as failed evidence', () => {
    const status = getAlarmEvidenceStatus({
      id: 'alarm-2',
      images: [],
      extra_data: {
        snapshot_capture: {
          success: false,
          reason: 'latest_frame_unavailable',
        },
      },
    })

    expect(status.hasImage).toBe(false)
    expect(status.label).toBe('截图失败')
    expect(status.reason).toBe('最新画面不可用')
  })

  it('builds image URLs from alarm ids', () => {
    global.window = { location: { origin: 'http://127.0.0.1:8000' } }

    expect(buildAlarmImageUrl('alarm-3', 1)).toBe('http://127.0.0.1:8000/api/alarms/alarm-3/images/1')
  })
})
