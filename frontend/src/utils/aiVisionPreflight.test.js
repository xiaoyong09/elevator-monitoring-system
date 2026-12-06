import { describe, expect, it } from 'vitest'

import {
  buildAIVisionLoadBars,
  buildAIVisionMetricTiles,
  buildAIVisionPipelineSteps,
  buildAIVisionSettingsMetricTiles,
  formatAIVisionPreflightSummary,
  getAIVisionReadinessType,
} from './aiVisionPreflight'

describe('AI vision preflight helpers', () => {
  it('does not present unknown CPU load as zero load or measured capacity', () => {
    const payload = { enabled: true, ready: true, input_size: 640,
      resource_plan: { capacity_status: 'requires_field_measurement', estimated_cpu_increase_percent: {},
        guidance: '先测 1 路' } }
    expect(buildAIVisionMetricTiles(payload)[1]).toMatchObject({ value: '待实测', hint: '先测 1 路' })
    expect(buildAIVisionLoadBars(payload)).toEqual([
      { label: '3 路试点', value: '待实测', percent: 0, tone: 'blue', hint: '先测 1 路' },
      { label: '16 路全量', value: '待实测', percent: 0, tone: 'blue', hint: '先测 1 路' },
    ])
  })
  it('formats a disabled preflight as a safe inactive state', () => {
    const payload = {
      enabled: false,
      ready: false,
      status: 'disabled',
      message: '智能视觉复核未启用',
      resource_plan: {
        mode: '关闭',
        cpu_only_max_channels: 0,
      },
      warnings: [],
    }

    expect(getAIVisionReadinessType(payload)).toBe('info')
    expect(formatAIVisionPreflightSummary(payload)).toBe('人员识别未启用，疑似困人预警不可用；门状态监测继续运行。')
  })

  it('uses human-friendly metric tiles when review is disabled', () => {
    const payload = {
      enabled: false,
      ready: false,
      status: 'disabled',
      message: '智能视觉复核未启用',
      resource_plan: {
        mode: '关闭',
        cpu_only_max_channels: 0,
        estimated_cpu_increase_percent: {
          three_channels: [0, 0],
        },
      },
    }

    expect(buildAIVisionMetricTiles(payload)[1]).toEqual({
      label: '资源建议',
      value: '无负载',
      hint: '当前不会增加推理负载',
      tone: 'blue',
    })
  })

  it('formats a missing model preflight with resource guidance', () => {
    const payload = {
      enabled: true,
      ready: false,
      status: 'model_missing',
      message: '模型文件不存在',
      resource_plan: {
        mode: '低频疑似复核',
        cpu_only_max_channels: 4,
        estimated_cpu_increase_percent: {
          three_channels: [15, 40],
        },
      },
      warnings: ['请先填写可访问的本地模型文件路径'],
    }

    expect(getAIVisionReadinessType(payload)).toBe('warning')
    expect(formatAIVisionPreflightSummary(payload)).toContain('模型文件不存在')
    expect(formatAIVisionPreflightSummary(payload)).toContain('处理器建议最多 4 路')
    expect(formatAIVisionPreflightSummary(payload)).toContain('3 路预计增加 15%~40%')
  })

  it('builds compact tiles for the settings status panel', () => {
    const payload = {
      enabled: true,
      ready: false,
      status: 'model_missing',
      message: '模型文件不存在',
      trigger_mode: 'candidate',
      min_interval_seconds: 1,
      input_size: 320,
      resource_plan: {
        mode: '低频疑似复核',
        cpu_only_max_channels: 4,
        estimated_cpu_increase_percent: {
          three_channels: [15, 40],
        },
      },
    }

    expect(buildAIVisionMetricTiles(payload)).toEqual([
      {
        label: '当前状态',
        value: '未就绪',
        hint: '模型文件不存在',
        tone: 'warning',
      },
      {
        label: '资源建议',
        value: '4 路',
        hint: '3 路预计增加 15%~40%',
        tone: 'blue',
      },
      {
        label: '复核策略',
        value: '低频疑似复核',
        hint: '每 1 秒，输入 320 尺寸',
        tone: 'green',
      },
    ])
  })

  it('builds resource pressure bars from preflight estimates', () => {
    const payload = {
      enabled: true,
      ready: false,
      status: 'model_missing',
      message: '模型文件不存在',
      resource_plan: {
        estimated_cpu_increase_percent: {
          three_channels: [15, 40],
          sixteen_channels: [80, 180],
        },
      },
    }

    expect(buildAIVisionLoadBars(payload)).toEqual([
      {
        label: '3 路试点',
        value: '15%~40%',
        percent: 40,
        tone: 'green',
        hint: '适合先行验证',
      },
      {
        label: '16 路全量',
        value: '80%~180%',
        percent: 100,
        tone: 'danger',
        hint: '建议拆分或使用加速设备',
      },
    ])
  })

  it('exposes target statistics and tracking capability tiles', () => {
    const payload = {
      enabled: true,
      ready: true,
      status: 'ready',
      message: '模型配置可用',
      trigger_mode: 'candidate',
      min_interval_seconds: 1,
      input_size: 320,
      resource_plan: {
        mode: '低频疑似复核',
      },
    }

    const tiles = buildAIVisionSettingsMetricTiles(payload)

    expect(tiles).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          label: '目标统计',
          value: '待运行样本',
          hint: '人/物数量由监控诊断回传',
          tone: 'blue',
        }),
        expect.objectContaining({
          label: '目标追踪',
          value: '已接入',
          hint: '报警截图显示 track id 与停留秒数',
          tone: 'green',
        }),
      ]),
    )
  })

  it('builds a visual review pipeline from preflight state', () => {
    const payload = {
      enabled: true,
      ready: false,
      status: 'model_missing',
      message: '模型文件不存在',
    }

    expect(buildAIVisionPipelineSteps(payload)).toEqual([
      {
        label: '视频采样',
        status: '固定间隔采样',
        active: true,
        tone: 'green',
      },
      {
        label: '样本队列',
        status: '保留最新画面',
        active: true,
        tone: 'blue',
      },
      {
        label: '人员识别',
        status: '模型文件不存在',
        active: false,
        tone: 'warning',
      },
      {
        label: '疑似困人预警',
        status: '人员预警不可用',
        active: false,
        tone: 'blue',
      },
    ])
  })
})
