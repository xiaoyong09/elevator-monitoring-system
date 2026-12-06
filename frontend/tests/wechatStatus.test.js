import { describe, expect, it } from 'vitest'

import {
  deriveWeChatGuidance,
  deriveWeChatNotificationBlocker,
  getWeChatFieldText,
} from '../src/utils/wechatStatus'

describe('wechat status guidance', () => {
  it('flags unconfigured wechat status', () => {
    const result = deriveWeChatGuidance({
      configured: false,
      validation_status: 'never',
      validation_error: '',
    })

    expect(result.showReminder).toBe(true)
    expect(result.title).toBe('公众号推送未完成配置')
  })

  it('flags configured but unvalidated status', () => {
    const result = deriveWeChatGuidance({
      configured: true,
      validation_status: 'failed',
      validation_error: 'missing_openid',
    })

    expect(result.showReminder).toBe(true)
    expect(result.description).toContain('责任人缺少微信接收标识')
    expect(result.description).not.toMatch(/[A-Za-z]/)
  })

  it('hides reminder when wechat status is verified', () => {
    const result = deriveWeChatGuidance({
      configured: true,
      validation_status: 'success',
      validation_error: '',
    })

    expect(result.showReminder).toBe(false)
  })

  it('returns a blocking repair target when wechat config is incomplete', () => {
    const result = deriveWeChatNotificationBlocker({
      status: {
        configured: false,
        missing_fields: ['wechat_enabled', 'wechat_app_id'],
      },
      assignee: {
        id: 'assignee-1',
        name: '值守甲',
        wechat_openid: 'openid-1',
      },
    })

    expect(result.blocked).toBe(true)
    expect(result.code).toBe('wechat_not_configured')
    expect(result.actionTarget).toBe('settings-wechat')
    expect(result.message).toContain('启用公众号推送')
  })

  it('returns a blocking repair target when assignee lacks openid', () => {
    const result = deriveWeChatNotificationBlocker({
      status: {
        configured: true,
      },
      assignee: {
        id: 'assignee-2',
        name: '值守乙',
        wechat_openid: '',
      },
    })

    expect(result.blocked).toBe(true)
    expect(result.code).toBe('missing_openid')
    expect(result.actionTarget).toBe('assignees')
    expect(result.message).toContain('值守乙')
  })

  it('maps the wechat enable switch as a required field', () => {
    expect(getWeChatFieldText('wechat_enabled')).toBe('启用公众号推送')
  })
})
