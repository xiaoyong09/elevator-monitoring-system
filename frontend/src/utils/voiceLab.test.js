import { describe, it, expect } from 'vitest'
import { formatVoiceMs, canConfirmVoice, voiceConclusion, voiceNetworkConclusion, voiceTransportFacts } from './voiceLab'

describe('voice rehearsal evidence', () => {
  it('distinguishes missing duration from measured zero', () => {
    expect(formatVoiceMs(null)).toBe('—')
    expect(formatVoiceMs(0)).toBe('0 ms')
  })
  it('never counts preparation or an in-flight job as audible', () => {
    expect(canConfirmVoice({ prepare: true, status: 'ready' })).toBe(false)
    expect(canConfirmVoice({ status: 'sending' })).toBe(false)
    expect(canConfirmVoice({ status: 'unconfirmed' })).toBe(true)
  })
  it('separates device uncertainty, computer audio and human confirmation', () => {
    expect(voiceConclusion({ response_uncertain: true })).toContain('不确定')
    expect(voiceConclusion({ target: 'local_speaker' })).toContain('后端电脑')
    expect(voiceConclusion({ audible_confirmed: false })).toBe('人工确认未听到')
    expect(voiceConclusion({ audible_confirmed: true })).toBe('人工确认听到')
  })
  it('distinguishes partial speech from a complete utterance', () => {
    expect(voiceConclusion({audible_confirmed:true,playback_complete:false})).toContain('未通过')
    expect(voiceConclusion({audible_confirmed:true,playback_complete:true})).toContain('完整听到')
  })
  it('keeps transport uncertainty separate from human complete playback', () => {
    const job={status:'unconfirmed',accepted:false,audible_confirmed:true,playback_complete:true,
      transport:{schema_version:1,upload_complete:true,bytes_offered:4160,payload_bytes:4160,
        response_headers_received:true,http_status:200,response_body_complete:false}}
    expect(voiceConclusion(job)).toContain('完整听到')
    expect(voiceNetworkConclusion(job)).toContain('设备结果未确认')
    expect(voiceNetworkConclusion(job)).toContain('不要据此自动重播')
    expect(voiceTransportFacts(job).find(f=>f.label==='设备响应正文').value).toContain('未完整')
  })
  it('does not infer an old expired task was silent or treat unknown timestamps as zero', () => {
    expect(voiceNetworkConclusion({status:'expired',upload_started_ms:78,transport:{}})).toContain('不能仅凭')
    expect(voiceNetworkConclusion({status:'expired',transport:{schema_version:1,bytes_offered:0}})).toContain('提交前')
    const facts=voiceTransportFacts({transport:{schema_version:1,upload_started_ms:0}})
    expect(facts.find(f=>f.label==='开始提交').value).toBe('0 ms')
    expect(facts.find(f=>f.label==='提交结束').value).toBe('—')
  })
})
