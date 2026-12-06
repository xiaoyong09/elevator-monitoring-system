export async function navigateFromMenu({ item, router, triggerScreenLaunch } = {}) {
  const path = item?.path
  if (!path || typeof router?.push !== 'function') {
    return false
  }

  if (path === '/' && typeof triggerScreenLaunch === 'function') {
    triggerScreenLaunch()
  }

  await router.push(path)
  return true
}
