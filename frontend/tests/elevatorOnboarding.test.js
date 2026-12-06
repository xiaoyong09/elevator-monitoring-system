import { describe, expect, it } from 'vitest'

import {
  buildResumeQuery,
  buildOnboardingReadiness,
  deriveDraftProgress,
  deriveResumeStep,
  deriveVendorCandidate,
  getOnboardingRoiChecklist,
  hasUsableOnboardingFrame,
} from '../src/utils/elevatorOnboarding'

describe('elevator onboarding helpers', () => {
  it('prefers diagnostics vendor hint when the form has not selected a vendor yet', () => {
    const result = deriveVendorCandidate({
      currentVendor: '',
      diagnostics: {
        streamVendorHint: 'hikvision',
      },
    })

    expect(result.value).toBe('hikvision')
    expect(result.source).toBe('diagnostics')
    expect(result.canApply).toBe(true)
  })

  it('marks ROI calibration incomplete until door, detection, and doorway regions are present', () => {
    const result = getOnboardingRoiChecklist([
      { type: 'door' },
      { type: 'mask' },
    ])

    expect(result.ready).toBe(false)
    expect(result.missingTypes).toEqual(['检测区', '门槛区'])
    expect(result.counts.door).toBe(1)
  })

  it('builds readiness blockers for missing frame, missing calibration, and missing openid', () => {
    const result = buildOnboardingReadiness({
      diagnostics: {
        latestFrameAvailable: false,
      },
      roiChecklist: {
        ready: false,
        missingTypes: ['门区', '检测区'],
      },
      calibrationSummary: null,
      voicePreflight: {
        accepted: false,
        runtimeAvailable: false,
        bannerType: 'warning',
        title: '语音不可用',
        message: 'TTS 运行时不可用',
      },
      wechatStatus: {
        configured: true,
        validation_status: 'failed',
        validation_error: 'missing_openid',
      },
      assignee: {
        id: 'assignee-1',
        name: '值守甲',
        wechat_openid: '',
      },
    })

    expect(result.ready).toBe(false)
    expect(result.blockingKeys).toContain('frame')
    expect(result.blockingKeys).toContain('roi')
    expect(result.blockingKeys).toContain('calibration')
    expect(result.blockingKeys).toContain('wechat-openid')
    expect(result.items.find((item) => item.key === 'voice').status).toBe('warning')
  })

  it('accepts a loaded snapshot image as first-frame evidence while diagnostics catch up', () => {
    expect(hasUsableOnboardingFrame({
      diagnostics: { latestFrameAvailable: false },
      snapshotLoaded: true,
    })).toBe(true)

    expect(hasUsableOnboardingFrame({
      diagnostics: { latestFrameAvailable: true },
      snapshotLoaded: false,
    })).toBe(true)

    expect(hasUsableOnboardingFrame({
      diagnostics: { latestFrameAvailable: false },
      snapshotLoaded: false,
    })).toBe(false)
  })

  it('derives draft progress from saved elevator data', () => {
    const result = deriveDraftProgress({
      elevator: {
        id: 'elevator-1',
        rois: [],
        last_calibration: null,
      },
      assignee: null,
    })

    expect(result.complete).toBe(false)
    expect(result.key).toBe('connectivity')
    expect(result.stepIndex).toBe(1)
    expect(result.actionLabel).toBe('继续接入')
  })

  it('resolves resume step conservatively from saved progress and live diagnostics', () => {
    const result = deriveResumeStep({
      preferredStep: 5,
      elevator: {
        id: 'elevator-1',
        rois: [
          { type: 'door' },
          { type: 'detection' },
        ],
      },
      diagnostics: {
        isRunning: true,
        latestFrameAvailable: false,
      },
      calibrationSummary: null,
      assignee: {
        id: 'assignee-1',
        wechat_openid: 'openid-1',
      },
    })

    expect(result).toBe(2)
  })

  it('builds a resumable onboarding query from draft state', () => {
    const result = buildResumeQuery({
      currentQuery: {
        tab: 'overview',
        id: 'legacy-id',
      },
      elevatorId: 'elevator-1',
      step: 4,
    })

    expect(result).toEqual({
      tab: 'overview',
      elevator_id: 'elevator-1',
      step: '4',
    })
  })

  it('clears onboarding resume query when there is no active draft', () => {
    const result = buildResumeQuery({
      currentQuery: {
        tab: 'overview',
        elevator_id: 'elevator-1',
        step: '3',
        id: 'legacy-id',
      },
      elevatorId: '',
      step: 0,
    })

    expect(result).toEqual({
      tab: 'overview',
    })
  })
})
