import { describe, it, expect } from 'vitest'
import { smokingStateLabel, smokingVoiceLabel, verdictLabel } from './smoking'
import { voiceEvents } from './voiceLab'

describe('smoking evidence display', () => {
  it('does not equate model candidates or delivery with real-world confirmation', () => {
    expect(smokingStateLabel('candidate')).toContain('复核')
    expect(smokingVoiceLabel({ status:'sent' })).toContain('实际出声待确认')
    expect(verdictLabel('uncertain')).toBe('证据不足')
    expect(smokingStateLabel('source_resolution_insufficient')).toContain('640×360')
  })
  it('exposes a separate office voice event', () => {
    expect(voiceEvents.find(event => event.key === 'smoking').label).toContain('模拟')
  })
})
