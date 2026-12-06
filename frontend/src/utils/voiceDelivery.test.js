import { describe, expect, it } from 'vitest'
import { getAlarmVoiceDeliveryStatus } from './voiceDelivery'

describe('getAlarmVoiceDeliveryStatus', () => {
  it('shows dispatcher evidence uncertainty without claiming the camera was silent', () => {
    const result=getAlarmVoiceDeliveryStatus({extra_data:{voice_delivery:{status:'unconfirmed',target:'camera_speaker',accepted:false,
      status_reason:'deadline_after_audio_started',transport:{schema_version:1,upload_complete:true,bytes_offered:4160,payload_bytes:4160,
        response_headers_received:true,http_status:200,response_body_complete:false}}}})
    expect(result.summary).toContain('未确认')
    expect(result.cameraDelivered).toBe(false)
    expect(result.siteConclusion).toContain('不要据此自动重播')
    expect(result.detail).toContain('HTTP 200')
    expect(result.detail).toContain('未完整接收')
  })
  it('only treats an acknowledged camera task as camera delivery and still requires hearing checks', () => {
    const result=getAlarmVoiceDeliveryStatus({extra_data:{voice_delivery:{status:'sent',target:'camera_speaker',accepted:true}}})
    expect(result.cameraDelivered).toBe(true)
    expect(result.summary).toContain('听感待确认')
    expect(result.siteConclusion).toContain('实际出声')
  })
  it('keeps local speaker playback distinct from camera-side delivery', () => {
    const result = getAlarmVoiceDeliveryStatus({
      extra_data: {
        voice_delivery: {
          accepted: true,
          message: 'played',
          delivery_target: 'local_speaker',
          camera_delivery_status: 'not_evaluated',
          fallback_used: false,
        },
      },
    })

    expect(result.summary).toBe('仅本机扬声器播放')
    expect(result.tagType).toBe('warning')
    expect(result.cameraDelivered).toBe(false)
    expect(result.localSpeakerOnly).toBe(true)
    expect(result.siteConclusion).toContain('不要记为摄像机外放成功')
  })

  it('marks camera failure with local fallback as fallback rather than camera success', () => {
    const result = getAlarmVoiceDeliveryStatus({
      extra_data: {
        voice_delivery: {
          accepted: true,
          message: 'fallback_local_played',
          delivery_target: 'local_speaker',
          camera_delivery_status: 'delivery_failed',
          camera_delivery_message: 'camera_timeout',
          camera_delivery_backend: 'hikvision_isapi_talkback',
          fallback_used: true,
          fallback_message: 'local_fallback_played',
        },
      },
    })

    expect(result.summary).toBe('摄像机外放失败，已回退本机扬声器')
    expect(result.tagType).toBe('warning')
    expect(result.cameraDelivered).toBe(false)
    expect(result.localSpeakerOnly).toBe(true)
    expect(result.blockReasonLabel).toBe('投递失败')
    expect(result.detail).toBe('摄像机响应超时')
    expect(result.siteConclusion).toContain('现场听到的是本机扬声器')
  })
})
