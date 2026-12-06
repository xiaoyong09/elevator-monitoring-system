import { localizeDiagnosticText } from './monitorDiagnostics'

function sanitizeEvidenceSegment(value, fallback) {
  const sanitized = String(value || '')
    .replace(/[^\w\u4e00-\u9fff]+/gu, '-')
    .replace(/^-+|-+$/g, '')

  return sanitized || fallback
}

function formatEvidenceTime(value) {
  if (!value) {
    return '未知时间'
  }

  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return '未知时间'
  }

  const pad = (part) => String(part).padStart(2, '0')

  return [
    date.getUTCFullYear(),
    pad(date.getUTCMonth() + 1),
    pad(date.getUTCDate()),
    pad(date.getUTCHours()),
    pad(date.getUTCMinutes()),
    pad(date.getUTCSeconds()),
  ].join('-')
}

export function buildSnapshotEvidenceFileName({ elevatorId, elevatorName, capturedAt }) {
  const safeName = sanitizeEvidenceSegment(elevatorName, '未命名电梯')
  const safeId = sanitizeEvidenceSegment(elevatorId, '未知编号')
  const safeTime = formatEvidenceTime(capturedAt)

  return `现场抓拍-${safeName}-${safeId}-${safeTime}.jpg`
}

export function buildDiagnosticsEvidenceFileName({ elevatorId, exportedAt }) {
  const safeId = sanitizeEvidenceSegment(elevatorId, '未知编号')
  const safeTime = formatEvidenceTime(exportedAt)

  return `监控诊断-${safeId}-${safeTime}.json`
}

export function buildFieldRecordTemplateText({
  elevator = {},
  diagnostics = null,
  snapshotFileName = '',
  diagnosticsFileName = '',
  generatedAt = '',
} = {}) {
  const lines = [
    '现场留档模板',
    `生成时间: ${generatedAt || '未记录'}`,
    `电梯: ${elevator.name || '-'}`,
    `电梯编号: ${elevator.id || '-'}`,
    `位置: ${elevator.location || '-'}`,
    `楼栋-楼层: ${(elevator.building || '-') + '-' + (elevator.floor || '-')}`,
    `诊断摘要: ${localizeDiagnosticText(diagnostics?.summary) || '状态待确认'}`,
    `最近错误: ${localizeDiagnosticText(diagnostics?.lastError) || '-'}`,
  ]

  if (diagnostics?.suggestedActions?.length) {
    lines.push('建议动作:')
    diagnostics.suggestedActions.forEach((action, index) => {
      lines.push(`${index + 1}. ${localizeDiagnosticText(action)}`)
    })
  }

  lines.push('建议归档附件:')
  lines.push(`- ${snapshotFileName || '现场抓拍-待补充'}`)
  lines.push(`- ${diagnosticsFileName || '监控诊断-待补充'}`)
  lines.push('- 烟雾测试报告路径：____________________')
  lines.push('- 测试记录表路径：____________________')

  return lines.join('\n')
}
