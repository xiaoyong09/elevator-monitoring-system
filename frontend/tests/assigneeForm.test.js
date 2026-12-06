import { describe, expect, it } from 'vitest'

import {
  createAssigneeFormModel,
  normalizeAssigneePayload,
} from '../src/utils/assigneeForm'

describe('assignee form helpers', () => {
  it('creates a fresh editable draft with safe defaults', () => {
    expect(createAssigneeFormModel()).toEqual({
      name: '',
      phone: '',
      wechat_openid: '',
      is_active: true,
      notes: '',
    })
  })

  it('normalizes assignee payload conservatively before save', () => {
    expect(normalizeAssigneePayload({
      name: '  值班员甲  ',
      phone: ' 13800138000 ',
      wechat_openid: ' openid-a ',
      is_active: false,
      notes: '  夜班备用  ',
    })).toEqual({
      name: '值班员甲',
      phone: '13800138000',
      wechat_openid: 'openid-a',
      is_active: false,
      notes: '夜班备用',
    })
  })
})
