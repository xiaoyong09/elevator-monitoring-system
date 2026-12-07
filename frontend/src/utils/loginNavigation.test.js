import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'

import { getSafeRedirectTarget, resolveAdminReturnTarget } from './loginNavigation'

const here = dirname(fileURLToPath(import.meta.url))
const loginSource = readFileSync(resolve(here, '../views/Login.vue'), 'utf-8')
const appSource = readFileSync(resolve(here, '../App.vue'), 'utf-8')
const themeCssSource = readFileSync(resolve(here, '../styles/easyaiot-theme.css'), 'utf-8')
const drawerSource = readFileSync(resolve(here, '../components/AiAssistantDrawer.vue'), 'utf-8')
const mobileSource = readFileSync(resolve(here, '../views/MobileAlarms.vue'), 'utf-8')

const mockRoutes = {
  '/': { path: '/', matched: [{}], meta: { visualMode: 'screen' } },
  '/login': { path: '/login', matched: [{}], meta: { hideShell: true, standalone: true } },
  '/m': { path: '/m', matched: [{}], meta: { mobile: true, hideShell: true } },
  '/elevators': { path: '/elevators', matched: [{}], meta: { title: '电梯台账' } },
  '/alarms': { path: '/alarms', matched: [{}], meta: { title: '告警记录' } },
  '/audit': { path: '/audit', matched: [{}], meta: { title: '审计日志' } },
  '/project-access': { path: '/project-access', matched: [{}], meta: { requiresWriteAccess: true } },
  '/settings': { path: '/settings', matched: [{}], meta: { requiresWriteAccess: true } },
}

const mockResolveRoute = (target) => {
  const pathname = target.split('?')[0].split('#')[0]
  return mockRoutes[pathname] || { path: pathname, matched: [], meta: {} }
}

describe('loginNavigation', () => {
  it('validates internal redirect targets safely', () => {
    expect(getSafeRedirectTarget('/alarms?status=pending')).toBe('/alarms?status=pending')
    expect(getSafeRedirectTarget('')).toBe('/')
    expect(getSafeRedirectTarget('https://evil.example.com')).toBe('/')
    expect(getSafeRedirectTarget('//evil.example.com')).toBe('/')
  })

  it('returns direct read-only admin redirect target when eligible', () => {
    expect(
      resolveAdminReturnTarget({
        redirect: '/alarms?status=pending',
        historyBack: '/',
        resolveRoute: mockResolveRoute,
      }),
    ).toBe('/alarms?status=pending')
  })

  it('skips write-protected redirect and falls back to read-only historyBack', () => {
    expect(
      resolveAdminReturnTarget({
        redirect: '/project-access',
        historyBack: '/alarms',
        resolveRoute: mockResolveRoute,
      }),
    ).toBe('/alarms')
  })

  it('falls back to /elevators when redirect and historyBack cannot open without login', () => {
    for (const historyBack of ['/', '/settings', '/login', '/m', '']) {
      expect(
        resolveAdminReturnTarget({
          redirect: '/project-access',
          historyBack,
          resolveRoute: mockResolveRoute,
        }),
      ).toBe('/elevators')
    }
  })

  it('rejects protocol-relative or unresolvable targets safely', () => {
    expect(
      resolveAdminReturnTarget({
        redirect: '//evil.example.com',
        historyBack: '/non-existent',
        resolveRoute: mockResolveRoute,
      }),
    ).toBe('/elevators')
  })

  it('renders both admin console and dashboard navigation links in Login.vue', () => {
    expect(loginSource).toContain('login-topbar__nav')
    expect(loginSource).toContain('← 管理后台')
    expect(loginSource).toContain('监控大屏')
    expect(loginSource).toContain('overflow-x: clip;')
  })

  it('prevents route shell jitter during transitions to and from /login', () => {
    expect(appSource).toContain('<router-view v-slot="{ Component, route: viewRoute }">')
    expect(appSource.match(/<router-view\b/g)?.length).toBe(1)
    expect(appSource).toContain('@after-leave="resetWindowScroll"')
    expect(appSource).toContain('class="standalone-route-shell"')

    const routeFadeMatch = themeCssSource.match(
      /\.route-fade-enter-from,\s*\.route-fade-leave-to\s*\{[\s\S]*?\}/,
    )
    expect(routeFadeMatch?.[0]).toBeTruthy()
    expect(routeFadeMatch[0]).not.toContain('translateY')
    expect(routeFadeMatch[0]).not.toContain('blur')
    expect(themeCssSource).toContain('.standalone-route-shell')
  })

  it('adds panel transition animations across tabs and mode switches', () => {
    expect(themeCssSource).toContain('.panel-swap-enter-active')
    expect(themeCssSource).toContain('@keyframes panelReveal')
    expect(themeCssSource).toContain('.settings-tabs .el-tab-pane')
    expect(themeCssSource).toContain('.pa-workspace')
    expect(themeCssSource).toContain('.amp-section')
    expect(themeCssSource).toContain('.cop-section')

    expect(loginSource).toContain('<Transition name="panel-swap" mode="out-in">')
    expect(drawerSource).toContain('<Transition name="panel-swap" mode="out-in">')
    expect(mobileSource).toContain('<Transition name="panel-swap" mode="out-in">')
  })
})
