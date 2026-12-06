import { describe, expect, it } from 'vitest'

import {
  buildDiagnosticsEvidenceFileName,
  buildFieldRecordTemplateText,
  buildSnapshotEvidenceFileName,
} from '../src/utils/fieldEvidence.js'

describe('buildSnapshotEvidenceFileName', () => {
  it('builds a stable filename for snapshot evidence', () => {
    const fileName = buildSnapshotEvidenceFileName({
      elevatorId: 'e-1',
      elevatorName: 'A栋 1号梯',
      capturedAt: '2026-04-04T10:30:45.000Z',
    })

    expect(fileName).toBe('现场抓拍-A栋-1号梯-e-1-2026-04-04-10-30-45.jpg')
  })

  it('falls back to unknown values when optional fields are missing', () => {
    const fileName = buildSnapshotEvidenceFileName({
      elevatorId: '',
      elevatorName: '',
      capturedAt: '',
    })

    expect(fileName).toBe('现场抓拍-未命名电梯-未知编号-未知时间.jpg')
  })

  it('builds a stable filename for diagnostics evidence', () => {
    const fileName = buildDiagnosticsEvidenceFileName({
      elevatorId: 'e-1',
      exportedAt: '2026-04-04T10:31:00.000Z',
    })

    expect(fileName).toBe('监控诊断-e-1-2026-04-04-10-31-00.json')
  })

  it('builds a copyable field record template text', () => {
    const text = buildFieldRecordTemplateText({
      elevator: {
        name: 'A栋 1号梯',
        id: 'e-1',
        location: '大堂',
        building: 'A栋',
        floor: '1F',
      },
      diagnostics: {
        summary: 'RTSP 连接失败',
        lastError: 'rtsp_connect_failed',
        suggestedActions: [
          '确认 RTSP 地址、账号密码和通道号是否正确',
          '先用 VLC 验证地址可播放',
        ],
      },
      snapshotFileName: '现场抓拍-A栋-1号梯-e-1-2026-04-04-10-30-45.jpg',
      diagnosticsFileName: '监控诊断-e-1-2026-04-04-10-31-00.json',
      generatedAt: '2026-04-04T10:31:00.000Z',
    })

    expect(text).toContain('现场留档模板')
    expect(text).toContain('电梯: A栋 1号梯')
    expect(text).toContain('电梯编号: e-1')
    expect(text).toContain('诊断摘要: 视频流连接失败')
    expect(text).toContain('最近错误: 视频流连接失败')
    expect(text).toContain('1. 确认 视频流地址、账号密码和通道号是否正确')
    expect(text).toContain('建议归档附件:')
    expect(text).toContain('现场抓拍-A栋-1号梯-e-1-2026-04-04-10-30-45.jpg')
    expect(text).toContain('监控诊断-e-1-2026-04-04-10-31-00.json')
  })
})
