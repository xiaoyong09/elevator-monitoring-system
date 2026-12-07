export function getSafeRedirectTarget(value, fallback = '/') {
  const normalized = String(value || '').trim()
  if (!normalized || !normalized.startsWith('/') || normalized.startsWith('//')) {
    return fallback
  }
  return normalized
}

export function resolveAdminReturnTarget({
  redirect,
  historyBack,
  resolveRoute,
  fallback = '/elevators',
} = {}) {
  const candidates = [redirect, historyBack]

  for (const candidate of candidates) {
    const normalized = getSafeRedirectTarget(candidate, '')
    if (!normalized || normalized === '/' || normalized.startsWith('/login')) {
      continue
    }

    if (typeof resolveRoute !== 'function') {
      continue
    }

    let resolved
    try {
      resolved = resolveRoute(normalized)
    } catch {
      continue
    }

    if (
      resolved
      && Array.isArray(resolved.matched)
      && resolved.matched.length > 0
      && resolved.path !== '/'
      && resolved.path !== '/login'
      && !resolved.meta?.requiresWriteAccess
      && !resolved.meta?.standalone
      && !resolved.meta?.mobile
      && resolved.meta?.visualMode !== 'screen'
    ) {
      return normalized
    }
  }

  return fallback
}
