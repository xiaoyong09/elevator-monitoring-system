import { describe, expect, it } from 'vitest'

import {
  THEME_PREFERENCES,
  getThemePreferenceLabel,
  normalizeThemePreference,
  resolveThemePreference,
} from './themePreference'

describe('themePreference', () => {
  it('uses dark mode as the stable fallback', () => {
    expect(normalizeThemePreference('unexpected')).toBe(THEME_PREFERENCES.DARK)
    expect(normalizeThemePreference(null)).toBe(THEME_PREFERENCES.DARK)
  })

  it('resolves the system preference from the system color scheme', () => {
    expect(resolveThemePreference(THEME_PREFERENCES.SYSTEM, true)).toBe(THEME_PREFERENCES.DARK)
    expect(resolveThemePreference(THEME_PREFERENCES.SYSTEM, false)).toBe(THEME_PREFERENCES.LIGHT)
  })

  it('keeps explicit theme selections independent from system preference', () => {
    expect(resolveThemePreference(THEME_PREFERENCES.DARK, false)).toBe(THEME_PREFERENCES.DARK)
    expect(resolveThemePreference(THEME_PREFERENCES.LIGHT, true)).toBe(THEME_PREFERENCES.LIGHT)
    expect(getThemePreferenceLabel(THEME_PREFERENCES.SYSTEM)).toBe('跟随系统')
  })
})
