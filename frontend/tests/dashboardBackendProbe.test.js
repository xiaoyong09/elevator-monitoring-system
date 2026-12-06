import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../src/utils/api', () => ({
  apiClient: {
    get: vi.fn(),
  },
}))

import { probeDashboardBackend } from '../src/utils/dashboardRefresh'
import { apiClient } from '../src/utils/api'

describe('dashboard backend probe', () => {
  beforeEach(() => {
    apiClient.get.mockReset()
  })

  it('uses the lightweight API health endpoint instead of monitor status', async () => {
    apiClient.get.mockResolvedValueOnce({ data: { status: 'healthy' } })

    const result = await probeDashboardBackend()

    expect(result).toEqual({ status: 'healthy' })
    expect(apiClient.get).toHaveBeenCalledWith('/system/health', {
      timeout: 2500,
    })
  })
})
