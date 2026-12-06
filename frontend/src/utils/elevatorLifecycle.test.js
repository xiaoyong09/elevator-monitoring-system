import { describe, expect, it } from 'vitest'

import {
  buildLifecycleEventForm,
  buildLifecycleEventPayload,
  deriveLifecycleDueState,
  formatLifecycleDate,
  getLifecycleDueTone,
  getLifecycleStageLabel,
  isLifecycleTerminalStatus,
  syncLifecycleCompletionDateForStatus,
  validateLifecycleEventPayload,
} from './elevatorLifecycle'

describe('elevatorLifecycle helpers', () => {
  it('formats labels and dates for lifecycle records', () => {
    expect(getLifecycleStageLabel('inspection')).toBe('年检')
    expect(formatLifecycleDate('2026-06-12T09:30:00')).toBe('2026-06-12')
    expect(getLifecycleDueTone('overdue')).toBe('red')
  })

  it('derives overdue and upcoming due states with the 30 day rule', () => {
    const now = new Date('2026-06-12T12:00:00')

    expect(deriveLifecycleDueState({ status: 'pending', due_at: '2026-06-11' }, now)).toBe('overdue')
    expect(deriveLifecycleDueState({ status: 'pending', due_at: '2026-07-12' }, now)).toBe('upcoming')
    expect(deriveLifecycleDueState({ status: 'pending', due_at: '2026-07-13' }, now)).toBe('scheduled')
    expect(deriveLifecycleDueState({ status: 'completed', due_at: '2026-06-11' }, now)).toBe('completed')
  })

  it('normalizes form payloads including text attachments', () => {
    const form = buildLifecycleEventForm({
      id: 'event-1',
      elevator_id: 'elevator-1',
      stage: 'maintenance',
      title: '季度维保',
      status: 'pending',
      due_at: '2026-06-12T00:00:00',
      attachments: ['a.pdf', 'b.pdf'],
    })

    form.attachmentsText = 'a.pdf\nb.pdf, c.pdf'
    const payload = buildLifecycleEventPayload(form)

    expect(form.due_at).toBe('2026-06-12')
    expect(payload.attachments).toEqual(['a.pdf', 'b.pdf', 'c.pdf'])
    expect(payload.title).toBe('季度维保')
  })

  it('validates lifecycle form payload date ordering and clears stale completion dates', () => {
    const openPayload = buildLifecycleEventPayload({
      elevator_id: 'elevator-1',
      stage: 'maintenance',
      title: '复核维保',
      status: 'pending',
      occurred_at: '2026-06-12',
      due_at: '2026-06-11',
      completed_at: '2026-06-13',
    })

    expect(openPayload.completed_at).toBeNull()
    expect(validateLifecycleEventPayload(openPayload)).toBe('到期日期不能早于发生日期')

    const completedPayload = buildLifecycleEventPayload({
      elevator_id: 'elevator-1',
      stage: 'maintenance',
      title: '完成维保',
      status: 'completed',
      occurred_at: '2026-06-12',
      completed_at: '2026-06-11',
    })

    expect(validateLifecycleEventPayload(completedPayload)).toBe('完成日期不能早于发生日期')
    expect(validateLifecycleEventPayload({ elevator_id: 'elevator-1', title: '正常记录' })).toBe('')
  })

  it('syncs completion dates when lifecycle status changes between open and terminal states', () => {
    const form = {
      status: 'pending',
      completed_at: '2026-06-10',
    }

    syncLifecycleCompletionDateForStatus(form, new Date('2026-06-12T09:00:00'))
    expect(form.completed_at).toBe('')

    form.status = 'completed'
    syncLifecycleCompletionDateForStatus(form, new Date('2026-06-12T09:00:00'))
    expect(form.completed_at).toBe('2026-06-12')
    expect(isLifecycleTerminalStatus(form.status)).toBe(true)

    form.completed_at = '2026-06-11'
    syncLifecycleCompletionDateForStatus(form, new Date('2026-06-12T09:00:00'))
    expect(form.completed_at).toBe('2026-06-11')

    form.status = 'in_progress'
    syncLifecycleCompletionDateForStatus(form, new Date('2026-06-12T09:00:00'))
    expect(form.completed_at).toBe('')
  })
})
