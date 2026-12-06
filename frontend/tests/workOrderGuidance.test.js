import { describe, expect, it } from 'vitest'

import {
  buildWorkOrderAssigneeSetupNotice,
  buildWorkOrderAuditEmptyNotice,
} from '../src/utils/workOrderGuidance'

describe('work order guidance helpers', () => {
  it('returns a setup notice when work orders exist but no assignee is configured', () => {
    expect(buildWorkOrderAssigneeSetupNotice({
      assigneeCount: 0,
      workOrderCount: 2,
    })).toEqual({
      type: 'warning',
      title: '尚未配置责任人',
      message: '当前工单可继续记录备注和状态，但分派、派单通知和超时提醒需要先配置责任人。',
      actionLabel: '去责任人管理',
    })
  })

  it('returns null when assignees are already available', () => {
    expect(buildWorkOrderAssigneeSetupNotice({
      assigneeCount: 1,
      workOrderCount: 2,
    })).toBeNull()
  })

  it('explains empty legacy work-order audit context', () => {
    expect(buildWorkOrderAuditEmptyNotice({
      resourceType: 'work_order',
      resourceId: 'work-order-1',
      itemCount: 0,
      error: '',
    })).toEqual({
      type: 'info',
      title: '当前工单还没有审计记录',
      message: '这通常是旧工单在工单审计上线前创建；后续分派、重新推送、处理备注和状态流转会自动记录到这里。',
    })
  })

  it('returns null when the audit view already has data', () => {
    expect(buildWorkOrderAuditEmptyNotice({
      resourceType: 'work_order',
      resourceId: 'work-order-1',
      itemCount: 1,
      error: '',
    })).toBeNull()
  })
})
