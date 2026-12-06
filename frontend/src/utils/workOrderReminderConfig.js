function isValidTimeString(value) {
  return /^([01]\d|2[0-3]):[0-5]\d$/.test(String(value || '').trim())
}

export function validateWorkOrderReminderConfig(config = {}) {
  const start = String(config.work_order_auto_reminder_quiet_hours_start || '').trim()
  const end = String(config.work_order_auto_reminder_quiet_hours_end || '').trim()

  if (!start && !end) {
    return { valid: true, message: '' }
  }
  if (!isValidTimeString(start) || !isValidTimeString(end)) {
    return { valid: false, message: '静默时段请使用 HH:MM 格式，例如 23:00 或 07:00。' }
  }

  return { valid: true, message: '' }
}
