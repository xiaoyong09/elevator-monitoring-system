export const THEME_PREFERENCES = Object.freeze({
  DARK: 'dark',
  LIGHT: 'light',
  SYSTEM: 'system',
})

const VALID_THEME_PREFERENCES = new Set(Object.values(THEME_PREFERENCES))

export function normalizeThemePreference(value, fallback = THEME_PREFERENCES.DARK) {
  return VALID_THEME_PREFERENCES.has(value) ? value : fallback
}

export function resolveThemePreference(preference, prefersDark = true) {
  const normalizedPreference = normalizeThemePreference(preference)

  if (normalizedPreference === THEME_PREFERENCES.SYSTEM) {
    return prefersDark ? THEME_PREFERENCES.DARK : THEME_PREFERENCES.LIGHT
  }

  return normalizedPreference
}

export function getThemePreferenceLabel(preference) {
  const labels = {
    [THEME_PREFERENCES.DARK]: '深色模式',
    [THEME_PREFERENCES.LIGHT]: '浅色模式',
    [THEME_PREFERENCES.SYSTEM]: '跟随系统',
  }

  return labels[normalizeThemePreference(preference)]
}
