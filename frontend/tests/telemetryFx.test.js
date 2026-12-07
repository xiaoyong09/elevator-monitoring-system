import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it } from 'vitest'

const ALL_KINDS = [
  'metric-shield',
  'metric-radar',
  'metric-ecg',
  'card-alarm',
  'card-loop',
  'card-access',
  'card-flow',
]

describe('Dashboard telemetry vector animations', () => {
  it('replaces static PNG sheets in DashboardScreen with live TelemetryFx components', () => {
    const dashboardSource = readFileSync(
      resolve(__dirname, '../src/views/DashboardScreen.vue'),
      'utf8',
    )

    expect(dashboardSource).not.toContain('dashboard-metric-ui-sheet.png')
    expect(dashboardSource).not.toContain('dashboard-visual-card-sheet.png')
    expect(dashboardSource).not.toContain('dashboard-visual-loop-bg.png')
    expect(dashboardSource).not.toContain('dashboard-visual-access-bg.png')
    expect(dashboardSource).toContain('visual-sparkline__flow')

    for (const kind of ALL_KINDS) {
      expect(dashboardSource).toContain(`kind="${kind}"`)
    }
  })

  it('implements all 7 SVG animation scenes and reduced-motion support in TelemetryFx', () => {
    const fxSource = readFileSync(
      resolve(__dirname, '../src/components/TelemetryFx.vue'),
      'utf8',
    )

    for (const kind of ALL_KINDS) {
      expect(fxSource).toContain(`'${kind}'`)
    }

    expect(fxSource).toContain('@keyframes tfxSpin')
    expect(fxSource).toContain('@keyframes tfxShieldScan')
    expect(fxSource).toContain('@keyframes tfxDashFlow')
    expect(fxSource).toContain('@keyframes tfxPacketFlow')
    expect(fxSource).toContain('@keyframes tfxRise')
    expect(fxSource).toContain('@media (prefers-reduced-motion: reduce)')
  })
})
