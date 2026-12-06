export const LIFECYCLE_STAGE_OPTIONS = [
  { value: 'onboarding', label: '建档接入' },
  { value: 'calibration', label: '调试校准' },
  { value: 'operation', label: '投运运行' },
  { value: 'maintenance', label: '维保' },
  { value: 'inspection', label: '年检' },
  { value: 'incident', label: '异常处置' },
  { value: 'suspended', label: '停用' },
  { value: 'retired', label: '报废' },
]

export const LIFECYCLE_STATUS_OPTIONS = [
  { value: 'planned', label: '计划中' },
  { value: 'pending', label: '待处理' },
  { value: 'in_progress', label: '处理中' },
  { value: 'completed', label: '已完成' },
  { value: 'cancelled', label: '已取消' },
]

export const LIFECYCLE_DUE_STATE_OPTIONS = [
  { value: 'overdue', label: '已逾期' },
  { value: 'upcoming', label: '30天内到期' },
  { value: 'scheduled', label: '已排期' },
  { value: 'none', label: '无到期' },
  { value: 'completed', label: '已完成' },
]

const STAGE_LABELS = Object.fromEntries(LIFECYCLE_STAGE_OPTIONS.map((item) => [item.value, item.label]))
const STATUS_LABELS = Object.fromEntries(LIFECYCLE_STATUS_OPTIONS.map((item) => [item.value, item.label]))
const DUE_STATE_LABELS = Object.fromEntries(LIFECYCLE_DUE_STATE_OPTIONS.map((item) => [item.value, item.label]))
const TERMINAL_STATUSES = ['completed', 'cancelled']

export function getLifecycleStageLabel(value = '') {
  return STAGE_LABELS[value] || value || '-'
}

export function getLifecycleStatusLabel(value = '') {
  return STATUS_LABELS[value] || (value === 'inferred' ? '台账推导' : value) || '-'
}

export function getLifecycleDueStateLabel(value = '') {
  return DUE_STATE_LABELS[value] || '无到期'
}

export function getLifecycleDueTone(value = '') {
  if (value === 'overdue') {
    return 'red'
  }
  if (value === 'upcoming') {
    return 'amber'
  }
  if (value === 'completed') {
    return 'green'
  }
  if (value === 'scheduled') {
    return 'blue'
  }
  return 'blue'
}

export function getLifecycleStatusTone(value = '') {
  if (value === 'completed') {
    return 'green'
  }
  if (value === 'cancelled') {
    return 'blue'
  }
  if (value === 'in_progress') {
    return 'amber'
  }
  return 'blue'
}

export function isLifecycleTerminalStatus(status = '') {
  return TERMINAL_STATUSES.includes(status)
}

function toDateOnly(value) {
  if (!value) {
    return ''
  }
  const raw = String(value)
  if (/^\d{4}-\d{2}-\d{2}$/.test(raw)) {
    return raw
  }
  const date = new Date(raw)
  if (Number.isNaN(date.getTime())) {
    return ''
  }
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

function parseDateOnly(value) {
  const normalized = toDateOnly(value)
  const match = normalized.match(/^(\d{4})-(\d{2})-(\d{2})$/)
  if (!match) {
    return null
  }
  const [, year, month, day] = match
  return new Date(Number(year), Number(month) - 1, Number(day))
}

export function formatLifecycleDate(value = '', fallback = '-') {
  return toDateOnly(value) || fallback
}

export function getLifecycleTodayDate(now = new Date()) {
  return toDateOnly(now)
}

export function normalizeLifecycleFilters(source = {}) {
  return {
    stage: String(source.stage || '').trim(),
    status: String(source.status || '').trim(),
    due_state: String(source.due_state || '').trim(),
    keyword: String(source.keyword || '').trim(),
  }
}

export function buildLifecycleRequestParams(filters = {}) {
  const normalized = normalizeLifecycleFilters(filters)
  return Object.fromEntries(
    Object.entries(normalized).filter(([, value]) => Boolean(value)),
  )
}

export function buildLifecycleEventForm(event = {}, elevatorId = '') {
  return {
    id: event.id || '',
    elevator_id: event.elevator_id || elevatorId || '',
    stage: event.stage || 'maintenance',
    title: event.title || '',
    status: event.status || 'pending',
    occurred_at: toDateOnly(event.occurred_at),
    due_at: toDateOnly(event.due_at),
    completed_at: toDateOnly(event.completed_at),
    responsible_party: event.responsible_party || '',
    vendor: event.vendor || '',
    certificate_no: event.certificate_no || '',
    notes: event.notes || '',
    attachmentsText: Array.isArray(event.attachments) ? event.attachments.join('\n') : '',
  }
}

export function buildLifecycleEventPayload(form = {}) {
  const attachments = String(form.attachmentsText || '')
    .split(/[\n,]/)
    .map((item) => item.trim())
    .filter(Boolean)
  const status = form.status || 'pending'

  return {
    elevator_id: form.elevator_id,
    stage: form.stage,
    title: String(form.title || '').trim(),
    status,
    occurred_at: form.occurred_at || null,
    due_at: form.due_at || null,
    completed_at: isLifecycleTerminalStatus(status) ? form.completed_at || null : null,
    responsible_party: String(form.responsible_party || '').trim(),
    vendor: String(form.vendor || '').trim(),
    certificate_no: String(form.certificate_no || '').trim(),
    notes: String(form.notes || '').trim(),
    attachments,
  }
}

export function syncLifecycleCompletionDateForStatus(form = {}, now = new Date()) {
  if (isLifecycleTerminalStatus(form.status)) {
    if (!form.completed_at) {
      form.completed_at = getLifecycleTodayDate(now)
    }
  } else {
    form.completed_at = ''
  }
  return form
}

export function validateLifecycleEventPayload(payload = {}) {
  if (!payload.elevator_id) {
    return '请先选择电梯'
  }
  if (!payload.title) {
    return '请填写生命周期记录标题'
  }
  if (payload.occurred_at && payload.due_at && payload.due_at < payload.occurred_at) {
    return '到期日期不能早于发生日期'
  }
  if (
    payload.occurred_at
    && payload.completed_at
    && payload.completed_at < payload.occurred_at
  ) {
    return '完成日期不能早于发生日期'
  }
  return ''
}

export function deriveLifecycleDueState(event = {}, now = new Date()) {
  if (isLifecycleTerminalStatus(event.status)) {
    return 'completed'
  }
  if (!event.due_at) {
    return 'none'
  }

  const dueDate = parseDateOnly(event.due_at)
  if (!dueDate) {
    return 'none'
  }

  const currentDate = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const nextThirtyDays = new Date(currentDate)
  nextThirtyDays.setDate(currentDate.getDate() + 30)

  if (dueDate < currentDate) {
    return 'overdue'
  }
  if (dueDate <= nextThirtyDays) {
    return 'upcoming'
  }
  return 'scheduled'
}
