import { describe, expect, it, vi } from 'vitest'

vi.mock('vue-router', () => ({
  createRouter: (options) => ({
    beforeEach: vi.fn(),
    getRoutes: () => options.routes,
  }),
  createWebHistory: () => ({}),
}))

const { routes } = await import('./index')

describe('router', () => {
  it('keeps staff H5 outside desktop authentication and realtime subscriptions', () => {
    const mobile = routes.find(route => route.path === '/m')
    expect(mobile.meta).toMatchObject({ mobile: true, hideShell: true })
    expect(mobile.meta.requiresWriteAccess).toBeUndefined()
  })
  it('includes the login route', () => {
    const paths = routes.map((route) => route.path)

    expect(paths).toContain('/login')
  })

  it('marks the dashboard route as a screen visual mode', () => {
    const dashboardRoute = routes.find((route) => route.path === '/')

    expect(dashboardRoute?.meta?.visualMode).toBe('screen')
  })

  it('redirects the legacy elevator onboarding route away from the wizard flow', () => {
    const onboardingRoute = routes.find((route) => route.path === '/elevators/onboarding')

    expect(onboardingRoute?.redirect({ query: {} })).toEqual({ path: '/elevators', query: {} })
    expect(onboardingRoute?.redirect({ query: { elevator_id: 'elevator-1' } })).toEqual({
      path: '/elevators',
      query: {},
    })
  })

  it('includes the audit log route', () => {
    const paths = routes.map((route) => route.path)

    expect(paths).toContain('/audit')
  })

  it('includes the lifecycle management route', () => {
    const route = routes.find((item) => item.path === '/lifecycle')

    expect(route?.name).toBe('LifecycleManagement')
    expect(route?.meta?.title).toBe('生命周期管理')
  })

  it('marks write-heavy routes with auth metadata', () => {
    const protectedPaths = routes
      .filter((route) => route.meta?.requiresWriteAccess)
      .map((route) => route.path)

    expect(protectedPaths).toEqual(expect.arrayContaining([
      '/settings',
      '/assignees',
      '/work-orders',
      '/lifecycle',
      '/elevators/:id/config',
    ]))
    expect(protectedPaths).not.toContain('/validation')
    expect(protectedPaths).not.toContain('/elevators/onboarding')
  })
})
