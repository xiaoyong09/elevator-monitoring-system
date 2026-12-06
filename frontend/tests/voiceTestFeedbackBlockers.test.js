import { describe, expect, it } from 'vitest'

import { buildVoiceTestFeedback } from '../src/utils/voiceTestFeedback.js'

describe('voice test blocker messaging', () => {
  it('explains Dahua blocker with recorder or vendor talkback guidance', () => {
    const result = buildVoiceTestFeedback({
      accepted: false,
      message: 'camera_delivery_blocked',
      delivery_target: 'none',
      delivery_summary: 'Dahua talkback path is blocked',
      camera_vendor: 'dahua',
      camera_vendor_label: '大华',
      camera_delivery_supported: false,
      camera_delivery_status: 'nvr_required',
      camera_route_strategy: 'vendor_sdk_required',
      camera_protocol_family: 'netsdk',
      camera_delivery_mode: 'camera_talkback',
      camera_adapter_key: 'dahua_netsdk_talkback',
    })

    expect(result.toastLevel).toBe('warning')
    expect(result.toastMessage).toContain('硬盘录像机或厂商对讲链路')
    expect(result.toastMessage).toContain('摄像机')
  })

  it('explains Ezviz cloud blocker with cloud-platform guidance', () => {
    const result = buildVoiceTestFeedback({
      accepted: false,
      message: 'camera_delivery_blocked',
      delivery_target: 'none',
      delivery_summary: 'Ezviz cloud talkback path is blocked',
      camera_vendor: 'ezviz',
      camera_vendor_label: '萤石云',
      camera_delivery_supported: false,
      camera_delivery_status: 'cloud_only_blocked',
      camera_route_strategy: 'cloud_platform_required',
      camera_protocol_family: 'ezviz_open_platform',
      camera_delivery_mode: 'cloud_talkback',
      camera_adapter_key: 'ezviz_open_platform_talkback',
    })

    expect(result.toastLevel).toBe('warning')
    expect(result.toastMessage).toContain('云平台')
    expect(result.toastMessage).toContain('摄像机')
  })
})
