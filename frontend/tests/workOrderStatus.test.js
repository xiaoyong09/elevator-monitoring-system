import { describe, expect, it } from 'vitest'

import {
  getMessageStatusTag,
  getMessageStatusText,
  getWorkOrderStatusTag,
  getWorkOrderStatusText,
} from '../src/utils/workOrderStatus'

describe('work order status helpers', () => {
  it('formats work order status text', () => {
    expect(getWorkOrderStatusText('notified')).toBe('已通知')
  })

  it('maps work order status tags for active and terminal states', () => {
    expect(getWorkOrderStatusTag('handling')).toBe('primary')
    expect(getWorkOrderStatusTag('closed')).toBe('info')
  })

  it('formats message status text and tags', () => {
    expect(getMessageStatusText('failed')).toBe('发送失败')
    expect(getMessageStatusTag('success')).toBe('success')
  })
})
