import { describe, expect, it } from 'vitest'
import { evidenceStatus, evidenceImageLabel, evidenceAlignment, evidenceImageUrl, evidenceTime } from './mobileEvidence'

describe('mobile alarm evidence', () => {
  it('explains pending evidence without implying a missing alarm or blocking a claim', () => {
    expect(evidenceStatus({ status: 'pending' })).toEqual({ label: '现场截图正在保存', description: '报警消息先行发送，图片保存后会自动出现在这里。' })
    expect(evidenceStatus({ status: 'failed' }).description).toContain('可继续接单')
    expect(evidenceStatus({ status: 'simulation' }).description).toContain('不代表视频识别或真实取证')
  })
  it('distinguishes source paired evidence, old attachments and context frames', () => {
    expect(evidenceImageLabel({ kind: 'trigger' })).toBe('报警时刻截图')
    expect(evidenceImageLabel({ kind: 'context' })).toBe('报警前后辅助画面')
    expect(evidenceImageLabel({ kind: 'unverified' })).toContain('时刻待核实')
    expect(evidenceAlignment({ kind: 'trigger', paired: false })).toContain('尚未确认')
    expect(evidenceAlignment({ kind: 'trigger', paired: true })).toContain('已配对')
    expect(evidenceAlignment({ kind: 'context', paired: true, offset_seconds: -2 })).toBe('报警前 2.0 秒')
    expect(evidenceAlignment({ kind: 'context', offset_seconds: 1.5 })).toBe('报警后 1.5 秒')
  })
  it('allows only the staff image endpoint and preserves protected authentication', () => {
    const url = '/api/access/alarms/alarm-a/images/0?v=0123456789abcdef0123'
    expect(evidenceImageUrl({ url }, 2)).toBe(`${url}&retry=2`)
    for (const unsafe of ['https://external.example/image.jpg', '//example.com/img', 'data:image/svg+xml,...', '/api/alarms/alarm-a/images/0']) {
      expect(evidenceImageUrl({ url: unsafe })).toBe('')
    }
  })
  it('does not substitute a save or query time for an unknown capture time', () => {
    expect(evidenceTime(null)).toBe('未记录')
    expect(evidenceTime('2026-12-06T17:24:52.123')).toBe('2026-12-06 17:24:52.123')
  })
})
