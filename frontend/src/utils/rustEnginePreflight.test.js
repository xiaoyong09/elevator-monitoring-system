import { describe, expect, it } from 'vitest'

import {
  buildRustEngineChannelRows,
  buildRustEngineMetricTiles,
  buildRustEnginePipelineSteps,
  formatRustEnginePreflightSummary,
  getRustEngineReadinessType,
  normalizeRustEnginePreflight,
  normalizeRustEngineProbeResult,
} from './rustEnginePreflight'

describe('Rust engine preflight helpers', () => {
  it('normalizes an available backend preflight payload', () => {
    const payload = normalizeRustEnginePreflight({
      available: true,
      health_label: '就绪',
      summary: 'Rust 监控引擎自检通过',
      binary_path: 'E:/cargo-targets/elevator-monitor-engine/debug/monitor-engine.exe',
      snapshot: {
        engine_name: 'Rust 监控引擎',
        status: 'ready',
        channel_count: 0,
        running_count: 0,
        channels: [],
      },
      suggested_actions: [],
    })

    expect(payload).toMatchObject({
      available: true,
      healthLabel: '就绪',
      summary: '高性能监控引擎自检通过',
      binaryPath: 'E:/cargo-targets/elevator-monitor-engine/debug/monitor-engine.exe',
      snapshot: {
        engineName: '高性能监控引擎',
        status: 'ready',
        channelCount: 0,
        runningCount: 0,
      },
      suggestedActions: [],
    })
    expect(getRustEngineReadinessType(payload)).toBe('success')
    expect(formatRustEnginePreflightSummary(payload)).toBe('高性能监控引擎自检通过，当前可作为后续视频通道迁移底座。')
  })

  it('builds compact metric tiles for the settings page', () => {
    const payload = normalizeRustEnginePreflight({
      available: true,
      health_label: '就绪',
      summary: 'Rust 监控引擎自检通过',
      snapshot: {
        engine_name: 'Rust 监控引擎',
        status: 'ready',
        channel_count: 3,
        running_count: 1,
      },
    })

    expect(buildRustEngineMetricTiles(payload)).toEqual([
      {
        label: '引擎状态',
        value: '就绪',
        hint: '高性能监控引擎自检通过',
        tone: 'green',
      },
      {
        label: '通道契约',
        value: '3 路',
        hint: '当前运行 1 路',
        tone: 'blue',
      },
      {
        label: '迁移阶段',
        value: '阶段一',
        hint: '自检与诊断桥接',
        tone: 'blue',
      },
    ])
  })

  it('keeps unavailable states clear and actionable', () => {
    const payload = normalizeRustEnginePreflight({
      available: false,
      health_label: '未接入',
      summary: 'Rust 监控引擎未找到',
      suggested_actions: ['设置 ELEVATOR_MONITOR_RUST_ENGINE 指向 monitor-engine 可执行文件'],
    })

    expect(getRustEngineReadinessType(payload)).toBe('warning')
    expect(formatRustEnginePreflightSummary(payload)).toBe('高性能监控引擎未找到，当前仍使用现有监控主链路。')
    expect(buildRustEngineMetricTiles(payload)[0]).toEqual({
      label: '引擎状态',
      value: '未接入',
      hint: '高性能监控引擎未找到',
      tone: 'warning',
    })
    expect(payload.suggestedActions[0]).toBe('设置引擎程序路径后重新自检')
  })

  it('describes the staged migration pipeline', () => {
    const payload = normalizeRustEnginePreflight({
      available: true,
      health_label: '就绪',
      summary: 'Rust 监控引擎自检通过',
      snapshot: { status: 'ready', channel_count: 3 },
    })

    expect(buildRustEnginePipelineSteps(payload)).toEqual([
      {
        label: '自检程序',
        status: '就绪',
        active: true,
        tone: 'green',
      },
      {
        label: '后端桥接',
        status: '已接入',
        active: true,
        tone: 'green',
      },
      {
        label: '通道注册',
        status: '已登记 3 路',
        active: true,
        tone: 'green',
      },
      {
        label: '取流迁移',
        status: '待验证',
        active: false,
        tone: 'blue',
      },
    ])
  })

  it('builds readable channel rows for runtime diagnostics', () => {
    const payload = normalizeRustEnginePreflight({
      available: true,
      health_label: '就绪',
      summary: 'Rust 监控引擎自检通过',
      snapshot: {
        status: 'ready',
        channel_count: 2,
        running_count: 0,
        channels: [
          {
            elevator_id: 'pilot-a',
            elevator_name: '2栋1单元',
            state: 'registered',
            connected: false,
            source_mask: 'rtsp://***:***@192.168.1.64/live',
            stream_scheme: 'rtsp',
            stream_runtime_support: true,
            readiness_label: '可进入取流验证',
            readiness_tone: 'green',
            next_action: '下一步可进行取流试跑',
          },
          {
            elevator_id: 'ezviz-a',
            elevator_name: '萤石云通道',
            state: 'registered',
            connected: false,
            source_mask: 'ezopen://open.ys7.com/ABCDEF/1.live',
            stream_scheme: 'ezopen',
            stream_runtime_support: false,
            readiness_label: '需改为本地直连',
            readiness_tone: 'warning',
            next_action: '先改为摄像头可直连的视频流地址',
          },
        ],
      },
    })

    expect(buildRustEngineChannelRows(payload)).toEqual([
      {
        id: 'pilot-a',
        name: '2栋1单元',
        stateLabel: '已登记',
        readinessLabel: '可进入取流验证',
        readinessTone: 'green',
        nextAction: '下一步可进行取流试跑',
        sourceMask: 'rtsp://***:***@192.168.1.64/live',
        sourceLabel: '已保存本地直连地址',
        schemeLabel: '本地视频流',
      },
      {
        id: 'ezviz-a',
        name: '萤石云通道',
        stateLabel: '已登记',
        readinessLabel: '需改为本地直连',
        readinessTone: 'warning',
        nextAction: '先改为摄像头可直连的视频流地址',
        sourceMask: 'ezopen://open.ys7.com/ABCDEF/1.live',
        sourceLabel: '厂商云地址暂不直连',
        schemeLabel: '厂商云地址',
      },
    ])
  })

  it('normalizes single-channel probe results for display', () => {
    expect(normalizeRustEngineProbeResult({
      elevator_id: 'pilot-a',
      elevator_name: '2栋1单元',
      status: 'first_frame_ok',
      supported: true,
      connected: true,
      first_frame_available: true,
      elapsed_ms: 128,
      frame_width: 1280,
      frame_height: 720,
      summary: '已取得首帧',
      next_action: '可进入下一阶段取流迁移评估',
    })).toEqual({
      elevatorId: 'pilot-a',
      elevatorName: '2栋1单元',
      status: 'first_frame_ok',
      tone: 'green',
      summary: '已取得首帧',
      nextAction: '可进入下一阶段取流迁移评估',
      elapsedLabel: '128 毫秒',
      frameLabel: '1280 × 720',
      stateLabel: '首帧通过',
    })

    expect(normalizeRustEngineProbeResult({
      status: 'unsupported_scheme',
      supported: false,
      summary: '当前地址不是本机可直连的视频流',
      next_action: '先改为摄像头可直连的视频流地址',
    })).toMatchObject({
      tone: 'warning',
      stateLabel: '地址需调整',
      frameLabel: '未取得画面',
    })
  })
})
