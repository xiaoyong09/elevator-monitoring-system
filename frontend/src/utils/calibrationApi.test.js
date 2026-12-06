import { describe, expect, it, vi } from 'vitest'

vi.mock('./api', () => ({
  apiClient: {
    post: vi.fn(),
  },
}))

import { apiClient as api } from './api'
import {
  CALIBRATION_REQUEST_TIMEOUT_MS,
  requestElevatorCalibration,
} from './calibrationApi'

describe('requestElevatorCalibration', () => {
  it('allows enough time for the backend calibration sampling window', async () => {
    api.post.mockResolvedValue({ data: { message: '校准完成' } })

    await requestElevatorCalibration('elevator-1')

    expect(CALIBRATION_REQUEST_TIMEOUT_MS).toBe(60000)
    expect(api.post).toHaveBeenCalledWith(
      '/elevators/elevator-1/calibrate',
      null,
      { timeout: CALIBRATION_REQUEST_TIMEOUT_MS },
    )
  })
})
