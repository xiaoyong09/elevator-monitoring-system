import { describe, expect, it } from 'vitest'
import { getRealtimeLinkStatus } from '../src/utils/realtimeLinkStatus'

describe('getRealtimeLinkStatus', () => {
  it('maps realtime socket states to visible Chinese status text', () => {
    expect(getRealtimeLinkStatus('open')).toMatchObject({
      tone: 'green',
      text: '实时链路在线',
      shortText: '在线',
      railText: '实时告警链路在线',
      attention: false,
    })

    expect(getRealtimeLinkStatus('reconnecting')).toMatchObject({
      tone: 'amber',
      text: '实时链路重连中',
      shortText: '重连中',
      attention: true,
    })

    expect(getRealtimeLinkStatus('message_error')).toMatchObject({
      tone: 'amber',
      text: '实时消息待校验',
      railText: '收到异常消息，等待下一帧',
      attention: true,
    })
  })

  it('falls back to a Chinese connecting state for unknown socket states', () => {
    expect(getRealtimeLinkStatus('unexpected')).toMatchObject({
      tone: 'blue',
      text: '实时链路连接中',
      shortText: '连接中',
    })
  })
})
