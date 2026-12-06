import { describe, it, expect, vi } from 'vitest'
import { createBackendHealthVerifier } from './backendHealthVerifier'

describe('backend health confirmation', () => {
  it('keeps a slow feature request separate from a healthy server', async () => {
    const unavailable = vi.fn(), available = vi.fn()
    const verifier = createBackendHealthVerifier({ probe: vi.fn().mockResolvedValue({}), unavailable, available })
    await verifier.verify(new Error('request timeout'))
    expect(unavailable).not.toHaveBeenCalled()
    expect(available).toHaveBeenCalledOnce()
  })
  it('requires two consecutive independent health failures', async () => {
    const unavailable = vi.fn(), probe = vi.fn().mockRejectedValue(new Error('offline'))
    const verifier = createBackendHealthVerifier({ probe, unavailable, available: vi.fn(), delay: async () => {} })
    await verifier.verify('error')
    expect(probe).toHaveBeenCalledTimes(2)
    expect(unavailable).toHaveBeenCalledWith('error')
  })
  it('ignores late failed probes after another request succeeds', async () => {
    let fail
    const unavailable = vi.fn()
    const verifier = createBackendHealthVerifier({ probe: () => new Promise((_, reject) => { fail = reject }), unavailable, available: vi.fn() })
    const pending = verifier.verify('error')
    verifier.recovered()
    fail(new Error('late failure'))
    await pending
    expect(unavailable).not.toHaveBeenCalled()
  })
})
