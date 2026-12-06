const CURRENT_OPERATOR_NAME_STORAGE_KEY = 'elevatorCurrentOperatorName'

function getStorage(storageOverride) {
  if (storageOverride) {
    return storageOverride
  }
  if (typeof window === 'undefined') {
    return null
  }
  return window.localStorage
}

export function getCurrentOperatorName(storageOverride) {
  try {
    return getStorage(storageOverride)?.getItem(CURRENT_OPERATOR_NAME_STORAGE_KEY) || ''
  } catch (e) {
    return ''
  }
}

export function setCurrentOperatorName(name, storageOverride) {
  try {
    const storage = getStorage(storageOverride)
    if (!storage) {
      return
    }

    const normalized = String(name || '').trim()
    if (normalized) {
      storage.setItem(CURRENT_OPERATOR_NAME_STORAGE_KEY, normalized)
    } else {
      storage.removeItem(CURRENT_OPERATOR_NAME_STORAGE_KEY)
    }
  } catch (e) {
    // ignore storage errors in unsupported environments
  }
}
