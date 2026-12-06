import { describe, expect, it, vi } from 'vitest'

import { navigateFromMenu } from './appNavigation'

describe('navigateFromMenu', () => {
  it('triggers the screen launch animation and navigates to the dashboard', async () => {
    const router = { push: vi.fn().mockResolvedValue(undefined) }
    const triggerScreenLaunch = vi.fn()

    await navigateFromMenu({
      item: { path: '/' },
      router,
      triggerScreenLaunch,
    })

    expect(triggerScreenLaunch).toHaveBeenCalledTimes(1)
    expect(router.push).toHaveBeenCalledWith('/')
  })

  it('navigates ordinary menu items without starting the dashboard animation', async () => {
    const router = { push: vi.fn().mockResolvedValue(undefined) }
    const triggerScreenLaunch = vi.fn()

    await navigateFromMenu({
      item: { path: '/elevators' },
      router,
      triggerScreenLaunch,
    })

    expect(triggerScreenLaunch).not.toHaveBeenCalled()
    expect(router.push).toHaveBeenCalledWith('/elevators')
  })
})
