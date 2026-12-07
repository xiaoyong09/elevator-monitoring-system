import { describe, expect, it } from 'vitest'

import preflightReport from './fixtures/deploymentPreflightBlocked'
import {
  buildDeploymentGate,
  getDeploymentGatePrimaryRoute,
  getDeploymentIssueRoute,
} from '../src/utils/deploymentGate'
import { buildDeploymentBlockerSummary } from '../src/utils/deploymentBlockerSummary'

describe('deployment gate helpers', () => {
  it('turns field preflight blockers into a hard delivery gate with clear repair routes', () => {
    const gate = buildDeploymentGate(preflightReport)

    expect(gate.blocked).toBe(true)
    expect(gate.ready).toBe(false)
    expect(gate.title).toBe('现场交付已拦截')
    expect(gate.statusText).toBe('不可交付')
    expect(gate.blockingNotice).toContain('未补齐前不要确认交付')
    expect(gate.items.map((item) => item.key)).toEqual([
      'missing_assignee',
      'missing_calibration',
      'vendor_unknown',
    ])
    expect(gate.items.map((item) => item.count)).toEqual([3, 3, 3])
    expect(gate.summaryText).toContain('缺失责任人 3 台')
    expect(gate.summaryText).toContain('缺失自动校准 3 台')
    expect(gate.summaryText).toContain('厂商未识别 3 台')

    expect(getDeploymentGatePrimaryRoute(gate)).toBe('/elevators')
    expect(getDeploymentIssueRoute(gate.items[0])).toBe('/elevators')
    expect(getDeploymentIssueRoute(gate.items[1])).toBe('/elevators/ef7d9df1-cec2-41d2-822a-3b80513d8154/config')
    expect(getDeploymentIssueRoute(gate.items[2])).toBe('/elevators/ef7d9df1-cec2-41d2-822a-3b80513d8154')
  })

  it('keeps exported summary from sounding like an optional warning when blockers exist', () => {
    const summary = buildDeploymentBlockerSummary(preflightReport)

    expect(summary).toContain('结论：不可交付')
    expect(summary).toContain('未补齐前请勿现场交付')
    expect(summary).not.toContain('暂不建议发布')
  })
})
