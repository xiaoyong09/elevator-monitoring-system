import { describe, expect, it } from 'vitest'

import { getAlarmVoiceDeliveryStatus } from '../src/utils/voiceDelivery'

describe('alarm voice delivery helpers', () => {
  it('maps camera speaker delivery into an operator-friendly success summary', () => {
    const status = getAlarmVoiceDeliveryStatus({
      extra_data: {
        voice_delivery: {
          delivery_target: 'camera_speaker',
          camera_delivery_status: 'delivered',
          camera_delivery_message: 'camera_audio_sent:g711',
          camera_delivery_backend: 'hikvision_isapi_talkback',
          fallback_used: false,
          fallback_message: '',
        },
      },
    })

    expect(status.available).toBe(true)
    expect(status.summary).toBe('摄像机外放成功')
    expect(status.tagType).toBe('success')
    expect(status.deliveryTargetLabel).toBe('摄像机外放')
    expect(status.cameraStatusLabel).toBe('投递成功')
    expect(status.backendLabel).toBe('海康厂商接口对讲')
    expect(status.detail).toBe('音频已下发（g711）')
  })

  it('surfaces local fallback when camera delivery fails', () => {
    const status = getAlarmVoiceDeliveryStatus({
      extra_data: {
        voice_delivery: {
          delivery_target: 'local_speaker',
          camera_delivery_status: 'delivery_failed',
          camera_delivery_message: 'camera_timeout',
          camera_delivery_backend: 'hikvision_isapi_talkback',
          fallback_used: true,
          fallback_message: 'local_fallback_played',
        },
      },
    })

    expect(status.available).toBe(true)
    expect(status.summary).toBe('摄像机外放失败，已回退本机扬声器')
    expect(status.tagType).toBe('warning')
    expect(status.deliveryTargetLabel).toBe('本机扬声器')
    expect(status.cameraStatusLabel).toBe('投递失败')
    expect(status.fallbackLabel).toBe('已回退本机扬声器')
    expect(status.detail).toBe('摄像机响应超时')
  })

  it('marks blocked camera routes as blocked instead of pretending success', () => {
    const status = getAlarmVoiceDeliveryStatus({
      extra_data: {
        voice_delivery: {
          delivery_target: 'none',
          camera_delivery_status: 'cloud_only_blocked',
          camera_delivery_message: '',
          camera_delivery_backend: '',
          fallback_used: false,
          fallback_message: '',
        },
      },
    })

    expect(status.available).toBe(true)
    expect(status.summary).toBe('摄像机链路阻断')
    expect(status.tagType).toBe('info')
    expect(status.deliveryTargetLabel).toBe('未投递')
    expect(status.cameraStatusLabel).toBe('仅支持云端对讲')
  })

  it('returns an unavailable placeholder when no voice delivery metadata exists', () => {
    const status = getAlarmVoiceDeliveryStatus({
      extra_data: {},
    })

    expect(status.available).toBe(false)
    expect(status.summary).toBe('-')
    expect(status.tagType).toBe('info')
  })
})
