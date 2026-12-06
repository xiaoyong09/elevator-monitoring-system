import { describe, expect, it } from 'vitest'
import { notificationDuration, notificationTime, notificationReadiness, receiptProgressLabels, followupLabels } from './projectNotifications'
describe('project notification diagnostics', () => {
  it('makes exhausted reminders and unknown delivery distinct from automatic waiting', () => {
    expect(receiptProgressLabels.reminder_exhausted).toContain('人工跟进')
    expect(receiptProgressLabels.delivery_unknown).toContain('人工核查')
    expect(followupLabels.confirmed_unclaimed).toBe('已确认但无人接单')
    expect(followupLabels.claimant_unavailable).toContain('转派')
  })
  it('keeps unknown timings distinct from a measured zero', () => {
    expect(notificationDuration(null)).toBe('—')
    expect(notificationDuration(undefined)).toBe('—')
    expect(notificationDuration(-1)).toBe('—')
    expect(notificationDuration(0)).toBe('0毫秒')
    expect(notificationDuration(1580)).toBe('1.58秒')
    expect(notificationTime(0)).toBe('—')
  })
  it('never labels local readiness as real phone delivery', () => {
    expect(notificationReadiness({ ready_for_attempt: true, all_recipients_ready: true })).toContain('手机送达待实测')
    expect(notificationReadiness({ ready_for_attempt: true, all_recipients_ready: false })).toContain('部分人员')
    expect(notificationReadiness({ ready_for_attempt: false })).toContain('尚未')
  })
})
