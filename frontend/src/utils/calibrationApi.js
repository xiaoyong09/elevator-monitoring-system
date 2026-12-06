import { apiClient as api } from './api'

export const CALIBRATION_REQUEST_TIMEOUT_MS = 60000

export function requestElevatorCalibration(elevatorId) {
  return api.post(
    `/elevators/${elevatorId}/calibrate`,
    null,
    { timeout: CALIBRATION_REQUEST_TIMEOUT_MS },
  )
}
