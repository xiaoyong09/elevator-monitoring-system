import { describe, expect, it } from 'vitest'

import preflight from '../../tests/fixtures/deploymentPreflightBlocked'
import {
  buildDeploymentBlockerFilename,
  buildDeploymentBlockerSummary,
} from './deploymentBlockerSummary'

describe('buildDeploymentBlockerSummary', () => {
  it('keeps the three real field blockers from the current deployment preflight', () => {
    const summary = buildDeploymentBlockerSummary(preflight)

    expect(summary).toContain('缺失责任人：3 台')
    expect(summary).toContain('缺失自动校准：3 台')
    expect(summary).toContain('厂商未识别：3 台')
    expect(summary).toContain('2栋1单元（轿厢位置）')
    expect(summary).toContain('一栋1单元（轿厢）')
  })

  it('keeps camera-side voice playback out of the delivery promise', () => {
    const summary = buildDeploymentBlockerSummary(preflight)

    expect(summary).toContain('当前不要承诺摄像机侧语音外放')
    expect(summary).toContain('本机/本地播报链路')
    expect(summary).not.toContain('摄像机侧语音外放已就绪')
  })
})

describe('buildDeploymentBlockerFilename', () => {
  it('uses a stable local timestamp in the exported text filename', () => {
    expect(buildDeploymentBlockerFilename(new Date('2026-06-12T17:42:30'))).toBe(
      '发布阻断摘要-20260612-1742.txt',
    )
  })
})
