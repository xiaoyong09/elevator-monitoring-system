import { describe, expect, it, vi } from 'vitest'

import { fetchWithTimeout, readResponseBlobWithTimeout, triggerBlobDownload } from './fileDownload'

describe('triggerBlobDownload', () => {
  it('appends a temporary link and revokes the object URL later', () => {
    const link = {
      style: {},
      click: vi.fn(),
      remove: vi.fn(),
    }
    const documentRef = {
      body: {
        appendChild: vi.fn(),
      },
      createElement: vi.fn(() => link),
    }
    const urlRef = {
      createObjectURL: vi.fn(() => 'blob:field-snapshot'),
      revokeObjectURL: vi.fn(),
    }
    const timers = {
      setTimeout: vi.fn((callback) => {
        timers.callback = callback
        return 1
      }),
    }

    const objectUrl = triggerBlobDownload({
      blob: new Blob(['demo']),
      filename: 'snapshot.jpg',
      documentRef,
      urlRef,
      timerRef: timers,
      revokeDelayMs: 1200,
    })

    expect(objectUrl).toBe('blob:field-snapshot')
    expect(documentRef.body.appendChild).toHaveBeenCalledWith(link)
    expect(link.href).toBe('blob:field-snapshot')
    expect(link.download).toBe('snapshot.jpg')
    expect(link.click).toHaveBeenCalledTimes(1)
    expect(link.remove).toHaveBeenCalledTimes(1)
    expect(urlRef.revokeObjectURL).not.toHaveBeenCalled()

    timers.callback()

    expect(timers.setTimeout).toHaveBeenCalledWith(expect.any(Function), 1200)
    expect(urlRef.revokeObjectURL).toHaveBeenCalledWith('blob:field-snapshot')
  })
})

describe('fetchWithTimeout', () => {
  it('passes an abort signal to fetch and clears the timeout', async () => {
    const clearTimeoutSpy = vi.spyOn(globalThis, 'clearTimeout')
    const fetchImpl = vi.fn(async (_url, options) => ({
      ok: true,
      signal: options.signal,
    }))

    const response = await fetchWithTimeout('/snapshot', {
      timeoutMs: 50,
      fetchImpl,
    })

    expect(fetchImpl).toHaveBeenCalledWith('/snapshot', expect.objectContaining({
      signal: expect.any(AbortSignal),
    }))
    expect(response.ok).toBe(true)
    expect(clearTimeoutSpy).toHaveBeenCalled()

    clearTimeoutSpy.mockRestore()
  })
})

describe('readResponseBlobWithTimeout', () => {
  it('returns the response blob when the body finishes before the timeout', async () => {
    const blob = new Blob(['snapshot'])
    const response = {
      blob: vi.fn(async () => blob),
    }

    await expect(readResponseBlobWithTimeout(response, { timeoutMs: 50 })).resolves.toBe(blob)
    expect(response.blob).toHaveBeenCalledTimes(1)
  })

  it('rejects when the response body stalls', async () => {
    vi.useFakeTimers()
    const clearTimeoutSpy = vi.spyOn(globalThis, 'clearTimeout')
    const response = {
      blob: vi.fn(() => new Promise(() => {})),
    }

    const promise = readResponseBlobWithTimeout(response, { timeoutMs: 25 })
    const expectation = expect(promise).rejects.toThrow('download_blob_timeout')
    await vi.advanceTimersByTimeAsync(25)

    await expectation
    expect(clearTimeoutSpy).toHaveBeenCalled()

    clearTimeoutSpy.mockRestore()
    vi.useRealTimers()
  })
})
