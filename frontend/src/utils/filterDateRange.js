export const DATE_PRESET_OPTIONS = [
  { label: '\u4eca\u5929', value: 'today' },
  { label: '\u8fd17\u5929', value: 'last7' },
  { label: '\u8fd130\u5929', value: 'last30' },
]

const DATE_PRESET_VALUES = new Set(
  DATE_PRESET_OPTIONS.map((item) => item.value),
)

const DAY_MS = 24 * 60 * 60 * 1000
const SHANGHAI_TIME_OFFSET_MS = 8 * 60 * 60 * 1000

function normalizeText(value = '') {
  return String(value || '').trim()
}

function padNumber(value) {
  return String(value).padStart(2, '0')
}

function isDateOnlyText(value = '') {
  return /^\d{4}-\d{2}-\d{2}$/.test(normalizeText(value))
}

function getShanghaiDayIndex(value) {
  const timestampMs = typeof value === 'number'
    ? value
    : new Date(normalizeText(value)).getTime()
  if (!Number.isFinite(timestampMs) || timestampMs <= 0) {
    return -1
  }
  return Math.floor((timestampMs + SHANGHAI_TIME_OFFSET_MS) / DAY_MS)
}

function buildShanghaiDateText(dayIndex) {
  const shiftedDate = new Date(dayIndex * DAY_MS)
  const year = shiftedDate.getUTCFullYear()
  const month = shiftedDate.getUTCMonth() + 1
  const day = shiftedDate.getUTCDate()
  return `${year}-${padNumber(month)}-${padNumber(day)}`
}

export function normalizeDateRange(dateRange = []) {
  const values = Array.isArray(dateRange) ? dateRange : []
  const startDate = isDateOnlyText(values[0]) ? normalizeText(values[0]) : ''
  const endDate = isDateOnlyText(values[1]) ? normalizeText(values[1]) : ''

  if (!startDate || !endDate) {
    return []
  }

  return startDate <= endDate
    ? [startDate, endDate]
    : [endDate, startDate]
}

export function buildDatePresetRange(presetKey = '', nowMs = Date.now()) {
  const normalizedPresetKey = normalizeText(presetKey)
  if (!DATE_PRESET_VALUES.has(normalizedPresetKey)) {
    return []
  }

  const currentDayIndex = getShanghaiDayIndex(nowMs)
  if (currentDayIndex < 0) {
    return []
  }

  const daySpan = normalizedPresetKey === 'today'
    ? 0
    : normalizedPresetKey === 'last7'
      ? 6
      : 29

  return [
    buildShanghaiDateText(currentDayIndex - daySpan),
    buildShanghaiDateText(currentDayIndex),
  ]
}

export function resolveDatePreset(dateRange = [], nowMs = Date.now()) {
  const normalizedDateRange = normalizeDateRange(dateRange)
  if (normalizedDateRange.length !== 2) {
    return ''
  }

  for (const option of DATE_PRESET_OPTIONS) {
    const presetRange = buildDatePresetRange(option.value, nowMs)
    if (
      presetRange[0] === normalizedDateRange[0]
      && presetRange[1] === normalizedDateRange[1]
    ) {
      return option.value
    }
  }

  return ''
}
