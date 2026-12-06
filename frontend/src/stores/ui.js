import { useMediaQuery, usePreferredDark, useStorage } from '@vueuse/core'
import { computed, watch } from 'vue'
import { defineStore } from 'pinia'

import {
  THEME_PREFERENCES,
  normalizeThemePreference,
  resolveThemePreference,
} from '../utils/themePreference'

const THEME_STORAGE_KEY = 'elevator-monitor:theme-preference'
const NAVIGATION_STORAGE_KEY = 'elevator-monitor:navigation-collapsed'
const DENSITY_STORAGE_KEY = 'elevator-monitor:content-density'

function applyDocumentTheme(theme) {
  if (typeof document === 'undefined') {
    return
  }

  document.documentElement.dataset.theme = theme
  document.documentElement.style.colorScheme = theme
}

export const useUiStore = defineStore('ui', () => {
  const themePreference = useStorage(THEME_STORAGE_KEY, THEME_PREFERENCES.DARK)
  const navigationCollapsed = useStorage(NAVIGATION_STORAGE_KEY, false)
  const contentDensity = useStorage(DENSITY_STORAGE_KEY, 'comfortable')
  const prefersDark = usePreferredDark()
  const isNarrowViewport = useMediaQuery('(max-width: 900px)')

  const resolvedTheme = computed(() => (
    resolveThemePreference(themePreference.value, prefersDark.value)
  ))
  const isDarkTheme = computed(() => resolvedTheme.value === THEME_PREFERENCES.DARK)
  const isCompactDensity = computed(() => contentDensity.value === 'compact')

  function setThemePreference(preference) {
    themePreference.value = normalizeThemePreference(preference)
  }

  function toggleTheme() {
    setThemePreference(isDarkTheme.value ? THEME_PREFERENCES.LIGHT : THEME_PREFERENCES.DARK)
  }

  function toggleNavigation() {
    navigationCollapsed.value = !navigationCollapsed.value
  }

  function toggleContentDensity() {
    contentDensity.value = isCompactDensity.value ? 'comfortable' : 'compact'
  }

  watch(resolvedTheme, applyDocumentTheme, { immediate: true })

  return {
    themePreference,
    navigationCollapsed,
    contentDensity,
    isNarrowViewport,
    resolvedTheme,
    isDarkTheme,
    isCompactDensity,
    setThemePreference,
    toggleTheme,
    toggleNavigation,
    toggleContentDensity,
  }
})
