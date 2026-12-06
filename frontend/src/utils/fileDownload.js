export async function fetchWithTimeout(url, options = {}) {
  const {
    timeoutMs = 15000,
    fetchImpl = globalThis.fetch,
    ...fetchOptions
  } = options

  if (typeof fetchImpl !== 'function') {
    throw new Error('fetch_unavailable')
  }

  const controller = new AbortController()
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs)

  try {
    return await fetchImpl(url, {
      ...fetchOptions,
      signal: controller.signal,
    })
  } finally {
    clearTimeout(timeoutId)
  }
}

export async function readResponseBlobWithTimeout(response, options = {}) {
  const {
    timeoutMs = 10000,
    timerRef = globalThis,
  } = options

  if (!response || typeof response.blob !== 'function') {
    throw new Error('response_blob_unavailable')
  }

  let timeoutId = null
  const timeoutPromise = new Promise((_, reject) => {
    if (typeof timerRef.setTimeout !== 'function') {
      return
    }

    timeoutId = timerRef.setTimeout(() => {
      const error = new Error('download_blob_timeout')
      error.name = 'TimeoutError'
      reject(error)
    }, timeoutMs)
  })

  try {
    if (timeoutId == null) {
      return await response.blob()
    }

    return await Promise.race([
      response.blob(),
      timeoutPromise,
    ])
  } finally {
    if (timeoutId != null && typeof timerRef.clearTimeout === 'function') {
      timerRef.clearTimeout(timeoutId)
    }
  }
}

export function triggerBlobDownload({
  blob,
  filename,
  documentRef = globalThis.document,
  urlRef = globalThis.URL,
  revokeDelayMs = 1000,
  timerRef = globalThis,
}) {
  if (!documentRef || !urlRef?.createObjectURL) {
    throw new Error('download_unavailable')
  }

  const objectUrl = urlRef.createObjectURL(blob)
  const link = documentRef.createElement('a')
  link.href = objectUrl
  link.download = filename
  link.style.display = 'none'

  documentRef.body?.appendChild?.(link)
  link.click()
  link.remove?.()

  const revoke = () => urlRef.revokeObjectURL?.(objectUrl)
  if (typeof timerRef.setTimeout === 'function') {
    timerRef.setTimeout(revoke, revokeDelayMs)
  } else {
    revoke()
  }

  return objectUrl
}
