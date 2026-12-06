import { buildApiUrl } from './api'

function normalizeBaseApiUrl(baseApiUrl) {
  const base = baseApiUrl || buildApiUrl('/api')
  return base.endsWith('/') ? base.slice(0, -1) : base
}

export function buildDashboardSnapshotUrl(elevatorId, {
  baseApiUrl,
  token = Date.now(),
  maxWidth = 480,
  quality = 65,
} = {}) {
  return buildElevatorSnapshotUrl(elevatorId, {
    baseApiUrl,
    token,
    includeStale: true,
    maxWidth,
    quality,
  })
}

export function buildElevatorSnapshotUrl(elevatorId, {
  baseApiUrl,
  token = Date.now(),
  includeStale = true,
  maxWidth,
  quality,
} = {}) {
  const params = new URLSearchParams()
  if (includeStale) {
    params.set('include_stale', 'true')
  }
  if (maxWidth) {
    params.set('max_width', String(maxWidth))
  }
  if (quality) {
    params.set('quality', String(quality))
  }
  params.set('t', String(token))

  return `${normalizeBaseApiUrl(baseApiUrl)}/elevators/${encodeURIComponent(elevatorId)}/snapshot?${params.toString()}`
}

export function buildElevatorLivePreviewUrl(elevatorId, {
  baseApiUrl,
  token = Date.now(),
  targetFps,
  maxWidth,
  quality,
} = {}) {
  const params = new URLSearchParams()
  if (targetFps) {
    params.set('target_fps', String(targetFps))
  }
  if (maxWidth) {
    params.set('max_width', String(maxWidth))
  }
  if (quality) {
    params.set('quality', String(quality))
  }
  params.set('t', String(token))

  return `${normalizeBaseApiUrl(baseApiUrl)}/elevators/${encodeURIComponent(elevatorId)}/live.mjpg?${params.toString()}`
}

export function hasUsableSnapshotFrame(diagnostics) {
  return Boolean(diagnostics?.latestFrameAvailable ?? diagnostics?.latest_frame_available)
}

export function shouldRequestSnapshotImage(elevatorId, diagnostics, backoffController) {
  if (!elevatorId || !hasUsableSnapshotFrame(diagnostics)) {
    return false
  }

  if (!backoffController?.shouldShowSnapshot) {
    return true
  }

  return backoffController.shouldShowSnapshot(elevatorId)
}

export function createSnapshotBackoffController({
  now = Date.now,
  cooldownMs = 30_000,
} = {}) {
  const backoffUntilById = new Map()

  function shouldShowSnapshot(elevatorId) {
    const backoffUntil = backoffUntilById.get(elevatorId)
    return !backoffUntil || now() >= backoffUntil
  }

  function recordSnapshotError(elevatorId) {
    backoffUntilById.set(elevatorId, now() + cooldownMs)
  }

  function recordSnapshotLoad(elevatorId) {
    backoffUntilById.delete(elevatorId)
  }

  function clearSnapshotBackoff(elevatorId) {
    if (elevatorId) {
      backoffUntilById.delete(elevatorId)
      return
    }

    backoffUntilById.clear()
  }

  return {
    shouldShowSnapshot,
    recordSnapshotError,
    recordSnapshotLoad,
    clearSnapshotBackoff,
  }
}
