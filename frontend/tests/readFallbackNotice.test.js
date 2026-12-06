import { describe, expect, it } from 'vitest'

import { buildReadFallbackNotice } from '../src/utils/readFallbackNotice'

describe('buildReadFallbackNotice', () => {
  it('returns a warning banner when stale data is still available', () => {
    const result = buildReadFallbackNotice({
      error: 'database is locked',
      itemCount: 3,
      entityLabel: '工单',
    })

    expect(result).toEqual({
      type: 'warning',
      title: '工单数据刷新失败，当前显示的是上次成功结果',
      message: '最近一次读取失败：服务读取异常。请稍后刷新页面或重试。',
    })
  })

  it('returns an error banner when no data is available after the read failure', () => {
    const result = buildReadFallbackNotice({
      error: 'request failed',
      itemCount: 0,
      entityLabel: '责任人',
    })

    expect(result).toEqual({
      type: 'error',
      title: '责任人数据读取失败',
      message: '最近一次读取失败：服务读取异常。当前暂无可展示的数据，请检查服务状态后重试。',
    })
  })

  it('returns null when there is no read error', () => {
    expect(buildReadFallbackNotice({
      error: '',
      itemCount: 5,
      entityLabel: '电梯',
    })).toBeNull()
  })
})
