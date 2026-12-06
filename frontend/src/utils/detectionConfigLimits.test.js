import { describe, expect, it } from 'vitest'

import {
  DEFAULT_TRAP_SUSPECT_THRESHOLD,
  TRAP_SUSPECT_THRESHOLD_LIMITS,
} from './detectionConfigLimits'

describe('detection config limits', () => {
  it('allows short trap threshold drills without changing the production default', () => {
    expect(TRAP_SUSPECT_THRESHOLD_LIMITS.min).toBe(10)
    expect(TRAP_SUSPECT_THRESHOLD_LIMITS.max).toBe(600)
    expect(TRAP_SUSPECT_THRESHOLD_LIMITS.step).toBe(5)
    expect(DEFAULT_TRAP_SUSPECT_THRESHOLD).toBe(90)
  })
})
