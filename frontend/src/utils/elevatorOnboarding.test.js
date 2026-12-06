import { describe, expect, it } from 'vitest'

import {
  deriveResumeStep,
  getOnboardingRoiChecklist,
  hasUsableOnboardingFrame,
} from './elevatorOnboarding'

describe('deriveResumeStep', () => {
  it('resumes at snapshot step once monitoring is running but the first frame is still unavailable', () => {
    const step = deriveResumeStep({
      preferredStep: '2',
      elevator: {
        id: 'elevator-1',
        rois: [],
        last_calibration: null,
      },
      diagnostics: {
        isRunning: true,
        latestFrameAvailable: false,
      },
    })

    expect(step).toBe(2)
  })

  it('resumes at ROI step once monitoring has a usable first frame and no ROIs are configured', () => {
    const step = deriveResumeStep({
      preferredStep: '3',
      elevator: {
        id: 'elevator-1',
        rois: [],
        last_calibration: null,
      },
      diagnostics: {
        isRunning: true,
        latestFrameAvailable: true,
      },
    })

    expect(step).toBe(3)
  })

  it('does not skip connectivity while monitoring is stopped', () => {
    const step = deriveResumeStep({
      preferredStep: '3',
      elevator: {
        id: 'elevator-1',
        rois: [],
        last_calibration: null,
      },
      diagnostics: {
        isRunning: false,
        latestFrameAvailable: false,
      },
    })

    expect(step).toBe(1)
  })
})

describe('hasUsableOnboardingFrame', () => {
  it('treats a loaded snapshot as usable first-frame evidence while diagnostics are catching up', () => {
    expect(hasUsableOnboardingFrame({
      diagnostics: {
        latestFrameAvailable: false,
      },
      snapshotLoaded: true,
    })).toBe(true)
  })
})

describe('getOnboardingRoiChecklist', () => {
  it('counts floor display regions without making them required', () => {
    const checklist = getOnboardingRoiChecklist([
      { type: 'door' },
      { type: 'detection' },
      { type: 'doorway' },
      { type: 'floor_display' },
    ])

    expect(checklist.ready).toBe(true)
    expect(checklist.missingTypes).toEqual([])
    expect(checklist.counts.floor_display).toBe(1)
  })

  it('requires a doorway region together with door and detection regions', () => {
    const checklist = getOnboardingRoiChecklist([
      { type: 'floor_display' },
      { type: 'mask' },
    ])

    expect(checklist.ready).toBe(false)
    expect(checklist.missingTypes).toEqual(['门区', '检测区', '门槛区'])
    expect(checklist.counts.floor_display).toBe(1)
  })
})
