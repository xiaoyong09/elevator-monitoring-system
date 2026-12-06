import { describe, expect, it } from 'vitest'
import { caseActions, createScopeGate, mobileApi, setStaffCsrf, notificationKindLabel, priorityLabels } from './mobileApi'

describe('staff project workflow', () => {
  it('distinguishes receipt reminders from initial delivery and unclaimed escalation', () => {
    expect(notificationKindLabel('initial')).toBe('首次通知')
    expect(notificationKindLabel('receipt_reminder:2')).toBe('未确认提醒 · 第2次')
    expect(notificationKindLabel('escalation')).toBe('未接单升级提醒')
    expect(notificationKindLabel('case_assignment:3')).toBe('任务转派通知')
    expect(priorityLabels.p1).toBe('P1紧急')
    expect(priorityLabels.p2).toBe('P2重要')
    expect(priorityLabels.p3).toBe('P3一般')
  })
  it('allows only the claimant or manager to continue and only a manager to close', () => {
    const alarm = { case_state: 'accepted', claimant_id: 'alice' }
    expect(caseActions(alarm, 'staff', 'bob')).toEqual([])
    expect(caseActions(alarm, 'staff', 'alice')).toEqual(['arrive'])
    expect(caseActions(alarm, 'manager', 'bob')).toEqual(['arrive'])
    expect(caseActions({ case_state: 'resolved' }, 'staff', 'alice')).toEqual([])
    expect(caseActions({ case_state: 'resolved' }, 'manager', 'bob')).toEqual(['close'])
    expect(caseActions({ case_state: 'waiting' }, 'viewer', 'alice')).toEqual([])
    expect(caseActions({ case_state: 'legacy_handling' }, 'manager', 'bob')).toEqual([])
  })
  it('rejects responses from a previous project or session', () => {
    const gate = createScopeGate()
    const projectA = gate.reset()
    expect(gate.matches(projectA)).toBe(true)
    const projectB = gate.reset()
    expect(gate.matches(projectA)).toBe(false)
    expect(gate.matches(projectB)).toBe(true)
    gate.reset()
    expect(gate.matches(projectB)).toBe(false)
  })
  it('sends staff CSRF without attaching the desktop operator token', async () => {
    setStaffCsrf('test-nonce')
    const response = await mobileApi.post('/test', {}, { adapter: async config => ({ data: config.headers, status: 200, statusText: 'OK', headers: {}, config }) })
    expect(response.data['X-Staff-CSRF']).toBe('test-nonce')
    expect(response.data['X-Operator-Token']).toBeUndefined()
    setStaffCsrf('')
  })
})
