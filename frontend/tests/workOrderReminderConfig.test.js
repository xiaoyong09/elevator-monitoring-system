import { describe, expect, it } from 'vitest'

import { validateWorkOrderReminderConfig } from '../src/utils/workOrderReminderConfig'

describe('work order reminder config helpers', () => {
  it('accepts empty quiet hours when automatic reminders stay enabled', () => {
    const result = validateWorkOrderReminderConfig({
      work_order_auto_reminder_enabled: true,
      work_order_auto_reminder_quiet_hours_start: '',
      work_order_auto_reminder_quiet_hours_end: '',
    })

    expect(result).toEqual({ valid: true, message: '' })
  })

  it('rejects invalid quiet hour format', () => {
    const result = validateWorkOrderReminderConfig({
      work_order_auto_reminder_enabled: true,
      work_order_auto_reminder_quiet_hours_start: '25:00',
      work_order_auto_reminder_quiet_hours_end: '07:00',
    })

    expect(result.valid).toBe(false)
    expect(result.message).toContain('静默时段')
  })
})
