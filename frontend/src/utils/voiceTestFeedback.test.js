import { describe, expect, it } from 'vitest'
import {
  buildVoiceTestFeedback,
  buildVoiceTestPreflight,
  shouldBlockVoiceCameraTest,
} from './voiceTestFeedback'

describe('buildVoiceTestFeedback', () => {
  it('keeps vendor sdk diagnostics visible when a selected elevator is unsupported', () => {
    const result = buildVoiceTestFeedback({
      accepted: false,
      message: 'voice_disabled',
      delivery_target: 'none',
      delivery_summary: 'Detected a Hikvision camera, but camera-side broadcast is not integrated.',
      camera_vendor: 'hikvision',
      camera_vendor_label: '海康威视',
      camera_delivery_supported: false,
      camera_delivery_status: 'adapter_missing',
      camera_route_strategy: 'vendor_sdk_required',
      camera_protocol_family: 'isapi_sdk',
      camera_delivery_mode: 'camera_talkback',
      camera_adapter_key: 'hikvision_isapi_talkback',
      camera_required_prerequisites: ['设备支持音频输入或双向对讲'],
      camera_missing_requirements: ['缺少 hikvision_isapi_talkback 适配器'],
      camera_capability_matrix: {
        route_strategy: 'vendor_sdk_required',
        protocol_family: 'isapi_sdk',
        delivery_mode: 'camera_talkback',
        adapter_key: 'hikvision_isapi_talkback',
      },
      suggested_actions: ['接入厂商 SDK'],
    })

    expect(result.toastLevel).toBe('warning')
    expect(result.cameraVendor).toBe('hikvision')
    expect(result.cameraVendorLabel).toBe('海康威视')
    expect(result.cameraDeliveryStatus).toBe('adapter_missing')
    expect(result.cameraRouteStrategy).toBe('vendor_sdk_required')
    expect(result.cameraProtocolFamily).toBe('isapi_sdk')
    expect(result.cameraDeliveryMode).toBe('camera_talkback')
    expect(result.cameraAdapterKey).toBe('海康厂商接口对讲')
    expect(result.cameraRequiredPrerequisites).toEqual(['设备支持音频输入或双向对讲'])
    expect(result.cameraMissingRequirements).toEqual(['缺少 海康厂商接口对讲 适配器'])
    expect(result.cameraCapabilityMatrix.adapter_key).toBe('hikvision_isapi_talkback')
    expect(result.showCapabilityCard).toBe(true)
    expect(result.suggestedActions).toEqual(['接入厂商接口'])
  })

  it('reports a successful local speaker playback clearly', () => {
    const result = buildVoiceTestFeedback({
      accepted: true,
      message: 'played',
      delivery_target: 'local_speaker',
      delivery_summary: '当前按钮仅测试本机扬声器。',
      camera_vendor: 'unknown',
      camera_vendor_label: '未识别',
      camera_delivery_supported: false,
      camera_delivery_status: 'not_evaluated',
      suggested_actions: [],
    })

    expect(result.toastLevel).toBe('success')
    expect(result.bannerType).toBe('success')
    expect(result.deliveryTargetLabel).toBe('本机扬声器')
    expect(result.ttsRenderStatusLabel).toBe('基础语音')
    expect(result.resultTitle).toBe('本机扬声器测试已执行')
    expect(result.localPlaybackLabel).toBe('本机扬声器已播放')
    expect(result.cameraPlaybackLabel).toBe('未触发摄像机外放')
    expect(result.blockReasonLabel).toBe('未选择电梯')
    expect(result.siteConclusion).toContain('不代表摄像机外放成功')
    expect(result.showCapabilityCard).toBe(true)
  })

  it('blocks a missing elevator even if a legacy payload says local playback succeeded', () => {
    const result = buildVoiceTestFeedback({
      accepted: true,
      message: 'played',
      delivery_target: 'local_speaker',
      delivery_summary: '历史日志中记录了本机播放，但没有选择电梯。',
      camera_vendor: 'unknown',
      camera_vendor_label: '未评估',
      camera_delivery_supported: false,
      camera_delivery_status: 'not_evaluated',
      camera_route_strategy: 'not_selected',
      camera_blocked_reason: 'not_selected',
      suggested_actions: ['如需验证摄像机外放，请先选择具体电梯。'],
    })

    expect(result.accepted).toBe(false)
    expect(result.fieldResult).toBe('camera_blocked')
    expect(result.toastLevel).toBe('warning')
    expect(result.bannerType).toBe('warning')
    expect(result.resultTitle).toBe('摄像机外放未执行')
    expect(result.toastMessage).toContain('选择具体电梯')
    expect(result.siteConclusion).toContain('未选择电梯')
    expect(result.cameraPlaybackLabel).toBe('摄像机外放被阻断')
    expect(shouldBlockVoiceCameraTest(result)).toBe(true)
  })

  it('reports a successful camera-side playback clearly', () => {
    const result = buildVoiceTestFeedback({
      accepted: true,
      message: 'camera_delivered',
      delivery_target: 'camera_speaker',
      delivery_summary: '已识别为海康设备，当前版本可优先尝试摄像机语音外放。',
      camera_vendor: 'hikvision',
      camera_vendor_label: '海康威视',
      camera_delivery_supported: true,
      camera_delivery_status: 'delivered',
      camera_route_strategy: 'vendor_sdk_required',
      camera_protocol_family: 'isapi_sdk',
      camera_delivery_mode: 'camera_talkback',
      camera_adapter_key: 'hikvision_isapi_talkback',
      camera_delivery_backend: 'hikvision_isapi_talkback',
    })

    expect(result.toastLevel).toBe('success')
    expect(result.deliveryTargetLabel).toBe('摄像机扬声器')
    expect(result.cameraStatusLabel).toBe('摄像机外放成功')
    expect(result.resultTitle).toBe('摄像机外放已执行')
    expect(result.localPlaybackLabel).toBe('未使用本机扬声器')
    expect(result.cameraPlaybackLabel).toBe('摄像机外放已投递')
    expect(result.blockReasonLabel).toBe('无')
    expect(result.siteConclusion).toContain('摄像机侧语音投递已成功')
    expect(result.toastMessage).toContain('摄像机')
    expect(result.showCapabilityCard).toBe(true)
  })

  it('keeps local fallback from being shown as a camera speaker success', () => {
    const result = buildVoiceTestFeedback({
      accepted: true,
      message: 'fallback_local_played',
      field_result: 'camera_failed_local_fallback',
      delivery_target: 'local_speaker',
      fallback_used: true,
      camera_vendor: 'hikvision',
      camera_vendor_label: '海康威视',
      camera_delivery_supported: true,
      camera_delivery_status: 'delivery_failed',
      camera_delivery_message: 'camera_timeout',
      camera_delivery_backend: 'hikvision_isapi_talkback',
    })

    expect(result.fieldResult).toBe('camera_failed_local_fallback')
    expect(result.toastLevel).toBe('warning')
    expect(result.bannerType).toBe('warning')
    expect(result.deliveryTargetLabel).toBe('本机扬声器')
    expect(result.cameraPlaybackLabel).toBe('摄像机外放失败')
    expect(result.siteConclusion).toContain('不要记为摄像机外放成功')
    expect(result.toastMessage).toContain('不要记为摄像机外放成功')
  })

  it('surfaces custom TTS rendering status separately from camera delivery', () => {
    const result = buildVoiceTestFeedback({
      accepted: true,
      message: 'camera_delivered',
      delivery_target: 'camera_speaker',
      delivery_summary: '已识别为海康设备，当前版本可优先尝试摄像机语音外放。',
      camera_vendor: 'hikvision',
      camera_vendor_label: '海康威视',
      camera_delivery_supported: true,
      camera_delivery_status: 'delivered',
      camera_route_strategy: 'vendor_sdk_required',
      camera_protocol_family: 'isapi_sdk',
      camera_delivery_mode: 'camera_talkback',
      camera_adapter_key: 'hikvision_isapi_talkback',
      camera_delivery_backend: 'hikvision_isapi_talkback',
      tts_provider: 'custom_http',
      custom_tts_provider: 'custom_http',
      tts_voice_id: 'voice-007',
      tts_render_status: 'rendered',
      tts_render_message: 'custom_http_rendered',
    })

    expect(result.ttsProvider).toBe('custom_http')
    expect(result.ttsProviderLabel).toBe('自定义 HTTP 音色')
    expect(result.ttsVoiceId).toBe('voice-007')
    expect(result.ttsRenderStatus).toBe('rendered')
    expect(result.ttsRenderStatusLabel).toBe('音色已生成')
    expect(result.ttsRenderMessage).toBe('自定义音色已生成')
  })

  it('keeps cloud-routed Ezviz diagnostics visible', () => {
    const result = buildVoiceTestFeedback({
      accepted: false,
      message: 'voice_disabled',
      delivery_target: 'none',
      delivery_summary: 'Ezviz devices must use the cloud platform talkback path.',
      camera_vendor: 'ezviz',
      camera_vendor_label: '萤石云',
      camera_model: 'CS-H4-V201-1H3WKFL',
      camera_identification_source: 'camera_vendor_model',
      camera_delivery_supported: false,
      camera_delivery_status: 'cloud_only_blocked',
      camera_route_strategy: 'cloud_platform_required',
      camera_protocol_family: 'ezviz_open_platform',
      camera_delivery_mode: 'cloud_talkback',
      camera_adapter_key: 'ezviz_open_platform_talkback',
      camera_required_prerequisites: ['开通萤石开放平台语音能力'],
      camera_missing_requirements: ['当前版本未接入 ezviz_open_platform_talkback'],
      suggested_actions: ['接入萤石开放平台'],
    })

    expect(result.cameraVendor).toBe('ezviz')
    expect(result.cameraModel).toBe('CS-H4-V201-1H3WKFL')
    expect(result.cameraIdentificationSource).toBe('camera_vendor_model')
    expect(result.cameraDeliveryStatus).toBe('cloud_only_blocked')
    expect(result.cameraRouteStrategy).toBe('cloud_platform_required')
    expect(result.cameraProtocolFamily).toBe('ezviz_open_platform')
    expect(result.cameraDeliveryMode).toBe('cloud_talkback')
    expect(result.cameraAdapterKey).toBe('萤石云语音链路')
    expect(result.cameraMissingRequirements).toEqual(['当前版本未接入 萤石云语音链路'])
    expect(result.showCapabilityCard).toBe(true)
  })

  it('surfaces local Hikvision-compatible routing for Ezviz H4 devices', () => {
    const result = buildVoiceTestFeedback({
      accepted: false,
      message: 'voice_disabled',
      delivery_target: 'none',
      delivery_summary: 'Ezviz H4 will use the Hikvision-compatible local talkback path.',
      camera_vendor: 'ezviz',
      camera_vendor_label: '萤石云',
      camera_model: 'CS-H4-V201-1H3WKFL',
      camera_identification_source: 'camera_vendor_model',
      camera_delivery_supported: true,
      camera_delivery_status: 'ready',
      camera_route_strategy: 'local_hikvision_compatible',
      camera_protocol_family: 'isapi_sdk',
      camera_delivery_mode: 'camera_talkback',
      camera_adapter_key: 'hikvision_isapi_talkback',
    })

    expect(result.cameraVendor).toBe('ezviz')
    expect(result.cameraModel).toBe('CS-H4-V201-1H3WKFL')
    expect(result.cameraRouteStrategy).toBe('local_hikvision_compatible')
    expect(result.cameraRouteLabel).toBe('海康兼容局域网链路')
    expect(result.cameraIdentificationSourceLabel).toBe('按人工填写厂商和型号识别')
    expect(result.cameraProtocolFamily).toBe('isapi_sdk')
    expect(result.cameraAdapterKey).toBe('海康厂商接口对讲')
    expect(result.showCapabilityCard).toBe(true)
  })

  it('surfaces Dahua NVR blockers explicitly', () => {
    const result = buildVoiceTestFeedback({
      accepted: false,
      message: 'camera_delivery_blocked',
      delivery_target: 'none',
      delivery_summary: '当前型号需要硬盘录像机或厂商接口对讲链路',
      camera_vendor: 'dahua',
      camera_vendor_label: '大华',
      camera_delivery_supported: false,
      camera_delivery_status: 'nvr_required',
      camera_route_strategy: 'vendor_sdk_required',
      camera_protocol_family: 'netsdk',
      camera_delivery_mode: 'camera_talkback',
      camera_adapter_key: 'dahua_netsdk_talkback',
      camera_missing_requirements: ['当前型号需要硬盘录像机或厂商接口对讲链路'],
      suggested_actions: ['先接入大华硬盘录像机或补齐大华厂商接口对讲适配器。'],
    })

    expect(result.toastLevel).toBe('warning')
    expect(result.cameraStatusLabel).toBe('当前型号需经硬盘录像机或厂商对讲链路')
    expect(result.cameraMissingRequirements).toEqual(['当前型号需要硬盘录像机或厂商接口对讲链路'])
    expect(result.resultTitle).toBe('摄像机外放未执行')
    expect(result.cameraPlaybackLabel).toBe('摄像机外放被阻断')
    expect(result.blockReasonLabel).toBe('当前型号需经硬盘录像机或厂商对讲链路')
    expect(result.siteConclusion).toContain('摄像机不会出声')
    expect(result.showCapabilityCard).toBe(true)
  })

  it('builds a blocker preflight banner before elevator selection', () => {
    const result = buildVoiceTestPreflight({
      message: 'camera_delivery_blocked',
      enabled: true,
      runtime_available: true,
      delivery_target: 'none',
      delivery_summary: '未选择电梯，无法验证摄像机外放；请先选择具体电梯后再测试。',
      camera_vendor: 'unknown',
      camera_vendor_label: '未评估',
      camera_delivery_supported: false,
      camera_delivery_status: 'not_evaluated',
      camera_route_strategy: 'not_selected',
      camera_blocked_reason: 'not_selected',
      camera_delivery_mode: 'local_only',
      suggested_actions: ['如需验证摄像机外放，请先选择具体电梯。'],
    })

    expect(result.bannerType).toBe('warning')
    expect(result.title).toContain('选择电梯')
    expect(result.message).toContain('无法验证摄像机外放')
    expect(result.localPlaybackLabel).toBe('未播放本机扬声器')
    expect(result.cameraPlaybackLabel).toBe('摄像机外放被阻断')
    expect(result.blockReasonLabel).toBe('未选择电梯')
    expect(result.siteConclusion).toContain('未选择电梯')
    expect(result.suggestedActions).toEqual(['如需验证摄像机外放，请先选择具体电梯。'])
    expect(shouldBlockVoiceCameraTest(result)).toBe(true)
  })

  it('builds a blocker preflight banner when the selected camera path is still unavailable', () => {
    const result = buildVoiceTestPreflight({
      message: 'camera_delivery_blocked',
      enabled: true,
      runtime_available: true,
      delivery_target: 'local_speaker',
      delivery_summary: '已识别为大华设备，但当前型号仍需硬盘录像机或厂商接口对讲链路。',
      camera_vendor: 'dahua',
      camera_vendor_label: '大华',
      camera_delivery_supported: false,
      camera_delivery_status: 'nvr_required',
      camera_route_strategy: 'vendor_sdk_required',
      camera_protocol_family: 'netsdk',
      camera_delivery_mode: 'camera_talkback',
      camera_adapter_key: 'dahua_netsdk_talkback',
      camera_missing_requirements: ['当前型号仍需硬盘录像机或厂商接口对讲链路'],
      suggested_actions: ['先接入大华硬盘录像机或补齐大华厂商接口对讲适配器。'],
    })

    expect(result.bannerType).toBe('warning')
    expect(result.title).toContain('不会直接从摄像机出声')
    expect(result.message).toContain('硬盘录像机或厂商接口')
    expect(result.cameraStatusLabel).toBe('当前型号需经硬盘录像机或厂商对讲链路')
  })

  it('guides users to fill vendor or protocol before unknown-camera speaker validation', () => {
    const result = buildVoiceTestPreflight({
      message: 'camera_delivery_blocked',
      enabled: false,
      runtime_available: false,
      delivery_target: 'none',
      delivery_summary: '未识别摄像头厂商或对讲协议，本次不会尝试摄像机外放。',
      camera_vendor: 'unknown',
      camera_vendor_label: '未识别',
      camera_delivery_supported: false,
      camera_delivery_status: 'vendor_unknown',
      camera_route_strategy: 'vendor_unknown',
      camera_protocol_family: '',
      camera_delivery_mode: '',
      camera_missing_requirements: ['缺少摄像头厂商、型号或对讲协议信息'],
      suggested_actions: ['补充摄像头厂商、型号和 RTSP/对讲协议信息后再测试。'],
    })

    expect(result.messageCode).toBe('camera_delivery_blocked')
    expect(result.fieldResult).toBe('camera_blocked')
    expect(result.bannerType).toBe('warning')
    expect(result.title).toContain('厂商')
    expect(result.title).toContain('协议')
    expect(result.message).toContain('不会尝试摄像机外放')
    expect(result.blockReasonLabel).toBe('未识别摄像头协议')
    expect(result.cameraPlaybackLabel).toBe('摄像机外放被阻断')
    expect(shouldBlockVoiceCameraTest(result)).toBe(true)
  })

  it('does not block the settings voice test when no camera blocker is present', () => {
    expect(shouldBlockVoiceCameraTest({
      message: 'local_speaker_only',
      camera_delivery_status: 'not_evaluated',
      camera_route_strategy: 'not_selected',
    })).toBe(true)

    expect(shouldBlockVoiceCameraTest({
      message: 'voice_disabled',
      camera_delivery_status: 'ready',
      camera_delivery_supported: true,
    })).toBe(false)
  })
})
