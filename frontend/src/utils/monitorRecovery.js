const RESUME_REFRESH_REASONS = new Set(['visibility', 'focus', 'pageshow', 'resume'])
const HEALTHY_STREAM_STATES = new Set(['streaming', 'frozen_suspected'])

function mergeMonitorRecoveryContext(currentContext = {}, nextContext = {}) {
  const safeCurrentContext = currentContext || {}
  const safeNextContext = nextContext || {}
  const merged = {
    ...safeCurrentContext,
    ...safeNextContext,
  }

  if (safeCurrentContext.forcePreviewRefresh || safeNextContext.forcePreviewRefresh) {
    merged.forcePreviewRefresh = true
  }

  return merged
}

export function shouldRefreshPreviewAfterRecovery({
  isMonitoring,
  reason = 'manual',
  previousDiagnostics = null,
  nextDiagnostics = null,
  forcePreviewRefresh = false,
} = {}) {
  if (!isMonitoring) {
    return false
  }

  if (forcePreviewRefresh) {
    return true
  }

  const nextFrameAvailable = Boolean(nextDiagnostics?.latestFrameAvailable)
  if (!nextFrameAvailable) {
    return false
  }

  if (RESUME_REFRESH_REASONS.has(reason)) {
    return true
  }

  const previousFrameAvailable = Boolean(previousDiagnostics?.latestFrameAvailable)
  if (!previousFrameAvailable && nextFrameAvailable) {
    return true
  }

  const previousStreamState = previousDiagnostics?.streamState || ''
  const nextStreamState = nextDiagnostics?.streamState || ''
  return previousStreamState !== nextStreamState && HEALTHY_STREAM_STATES.has(nextStreamState)
}

export function createMonitorRecoveryRunner(recoverFn) {
  let inFlightPromise = null
  let queuedContext = null
  let queuedPromise = null
  let resolveQueuedPromise = null
  let rejectQueuedPromise = null

  const startRecovery = (context) => {
    const currentPromise = Promise.resolve(recoverFn(context))
    inFlightPromise = currentPromise

    currentPromise.finally(() => {
      if (inFlightPromise === currentPromise) {
        inFlightPromise = null
      }

      if (!queuedContext) {
        return
      }

      const nextContext = queuedContext
      const nextResolve = resolveQueuedPromise
      const nextReject = rejectQueuedPromise

      queuedContext = null
      queuedPromise = null
      resolveQueuedPromise = null
      rejectQueuedPromise = null

      startRecovery(nextContext).then(nextResolve, nextReject)
    })

    return currentPromise
  }

  return function runMonitorRecovery(context = {}) {
    if (inFlightPromise) {
      queuedContext = mergeMonitorRecoveryContext(queuedContext, context)

      if (!queuedPromise) {
        queuedPromise = new Promise((resolve, reject) => {
          resolveQueuedPromise = resolve
          rejectQueuedPromise = reject
        })
      }

      return queuedPromise
    }

    return startRecovery(context)
  }
}
