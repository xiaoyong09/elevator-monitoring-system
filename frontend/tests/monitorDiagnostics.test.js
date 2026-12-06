import { describe, expect, it } from 'vitest'

import {
  buildMonitorDiagnosticsExportPayload,
  buildMonitorDiagnosticsSummaryText,
  extractMonitorErrorInfo,
  formatAIVisionInference,
  formatAIVisionState,
  formatAIVisionStatus,
  normalizeMonitorDiagnosticsPayload,
} from '../src/utils/monitorDiagnostics.js'

describe('monitor diagnostics helpers', () => {
  it('extracts backend diagnostics from axios-style errors', () => {
    const info = extractMonitorErrorInfo(
      {
        response: {
          data: {
            detail: {
              code: 'monitor_start_failed',
              message: 'monitor start failed: video stream open failed',
              diagnostics: {
                summary: 'video stream open failed',
                suggested_actions: ['verify the rtsp url', 'verify with vlc'],
                last_error: 'rtsp_connect_failed',
                latest_frame_available: false,
                is_running: false,
                read_failures: 0,
                fps: 0,
              },
            },
          },
        },
      },
      '启动失败',
    )

    expect(info).toMatchObject({
      title: '启动失败',
      code: 'monitor_start_failed',
      message: '监控启动失败：视频流打开失败',
      diagnostics: {
        summary: 'video stream open failed',
        suggestedActions: ['verify the rtsp url', 'verify with vlc'],
        lastError: 'rtsp_connect_failed',
        latestFrameAvailable: false,
        isRunning: false,
        readFailures: 0,
        fps: 0,
      },
    })
  })

  it('falls back to a plain message when diagnostics are unavailable', () => {
    const info = extractMonitorErrorInfo(new Error('network down'), '启动失败')

    expect(info).toMatchObject({
      title: '启动失败',
      code: '',
      message: '状态待确认',
      diagnostics: null,
    })
  })

  it('normalizes stream self-check fields from backend diagnostics payloads', () => {
    const diagnostics = normalizeMonitorDiagnosticsPayload({
      elevator_id: 'e-ezviz',
      elevator_name: 'Ezviz Elevator',
      elevator_exists: true,
      monitor_present: true,
      is_running: false,
      is_connected: false,
      latest_frame_available: false,
      last_frame_at: '',
      last_error: 'rtsp_connect_failed',
      read_failures: 0,
      fps: 0,
      rtsp_url: 'ezopen://open.ys7.com/ABCDEF123456/1.live',
      summary: 'current url is not a directly supported video stream',
      suggested_actions: ['switch to a direct rtsp:// url'],
      stream_url_scheme: 'ezopen',
      stream_url_kind: 'vendor_cloud',
      stream_vendor_hint: 'ezviz',
      stream_runtime_support: false,
      stream_self_check_summary: 'current url is not a directly supported video stream',
    })

    expect(diagnostics).toMatchObject({
      elevatorId: 'e-ezviz',
      elevatorName: 'Ezviz Elevator',
      rtspUrl: 'ezopen://open.ys7.com/ABCDEF123456/1.live',
      summary: 'current url is not a directly supported video stream',
      streamUrlScheme: 'ezopen',
      streamUrlKind: 'vendor_cloud',
      streamVendorHint: 'ezviz',
      streamRuntimeSupport: false,
      streamSelfCheckSummary: 'current url is not a directly supported video stream',
    })
  })

  it('keeps stream self-check fields in exported payloads', () => {
    const diagnostics = normalizeMonitorDiagnosticsPayload({
      elevator_id: 'e-1',
      elevator_name: 'Diag Elevator',
      elevator_exists: true,
      monitor_present: true,
      is_running: false,
      is_connected: false,
      latest_frame_available: false,
      last_frame_at: '2026-04-04T10:00:00',
      last_error: 'rtsp_connect_failed',
      read_failures: 2,
      fps: 0,
      rtsp_url: 'ezopen://open.ys7.com/ABCDEF123456/1.live',
      summary: 'current url is not a directly supported video stream',
      suggested_actions: ['switch to a direct rtsp:// url'],
      stream_url_scheme: 'ezopen',
      stream_url_kind: 'vendor_cloud',
      stream_vendor_hint: 'ezviz',
      stream_runtime_support: false,
      stream_self_check_summary: 'current url is not a directly supported video stream',
    })

    const exported = buildMonitorDiagnosticsExportPayload(diagnostics, {
      exportedAt: '2026-04-04T10:05:00',
      source: 'detail-page',
    })

    expect(exported).toMatchObject({
      exported_at: '2026-04-04T10:05:00',
      source: 'detail-page',
      diagnostics: {
        elevator_id: 'e-1',
        last_error: 'rtsp_connect_failed',
        stream_url_scheme: 'ezopen',
        stream_url_kind: 'vendor_cloud',
        stream_vendor_hint: 'ezviz',
        stream_runtime_support: false,
        stream_self_check_summary: 'current url is not a directly supported video stream',
      },
    })
  })

  it('normalizes and exports AI vision review diagnostics', () => {
    const diagnostics = normalizeMonitorDiagnosticsPayload({
      elevator_id: 'e-ai',
      elevator_name: 'AI Elevator',
      elevator_exists: true,
      monitor_present: true,
      is_running: true,
      is_connected: true,
      latest_frame_available: true,
      read_failures: 0,
      fps: 8,
      summary: 'monitor healthy',
      suggested_actions: [],
      ai_vision: {
        enabled: true,
        backend: 'opencv_dnn_onnx',
        status: 'inferred',
        state: 'person',
        confidence: 0.78,
        target_count: 1,
        inference_ms: 46.4,
        model_loaded: true,
        worker_alive: true,
        last_error: '',
      },
    })

    const exported = buildMonitorDiagnosticsExportPayload(diagnostics)

    expect(diagnostics.aiVision).toMatchObject({
      enabled: true,
      status: 'inferred',
      state: 'person',
      confidence: 0.78,
      targetCount: 1,
      inferenceMs: 46.4,
    })
    expect(exported.diagnostics.ai_vision).toMatchObject({
      status: 'inferred',
      state: 'person',
      target_count: 1,
      inference_ms: 46.4,
    })
    expect(formatAIVisionStatus(diagnostics.aiVision)).toBe('已完成复核')
    expect(formatAIVisionState(diagnostics.aiVision)).toBe('检出人员，置信度 78%')
    expect(formatAIVisionInference(diagnostics.aiVision)).toBe('46 毫秒')
  })

  it('builds readable summary text with stream self-check evidence', () => {
    const diagnostics = normalizeMonitorDiagnosticsPayload({
      elevator_id: 'e-1',
      elevator_name: 'Diag Elevator',
      elevator_exists: true,
      monitor_present: true,
      is_running: false,
      is_connected: false,
      latest_frame_available: false,
      last_frame_at: '',
      last_error: 'rtsp_connect_failed',
      read_failures: 2,
      fps: 0,
      rtsp_url: 'ezopen://open.ys7.com/ABCDEF123456/1.live',
      summary: 'current url is not a directly supported video stream',
      suggested_actions: ['switch to a direct rtsp:// url'],
      stream_url_scheme: 'ezopen',
      stream_url_kind: 'vendor_cloud',
      stream_vendor_hint: 'ezviz',
      stream_runtime_support: false,
      stream_self_check_summary: 'current url is not a directly supported video stream',
    })

    const summaryText = buildMonitorDiagnosticsSummaryText(diagnostics)

    expect(summaryText).toContain('最近错误: 视频流连接失败')
    expect(summaryText).toContain('流地址协议: 萤石云协议')
    expect(summaryText).toContain('流地址类型: 厂商云平台')
    expect(summaryText).toContain('厂商提示: 萤石')
    expect(summaryText).toContain('运行环境支持: 否')
    expect(summaryText).toContain('视频流自检: 当前地址不是可直接播放的视频流')
    expect(summaryText).toContain('1. 请切换为可直接访问的视频流地址')
  })

  it('localizes newer backend start-monitor messages', () => {
    const info = extractMonitorErrorInfo(
      {
        response: {
          data: {
            detail: {
              code: 'monitor_start_failed',
              message: 'unable to start monitor: current url is not a directly supported video stream',
              diagnostics: {
                summary: 'current url is not a directly supported video stream',
                suggested_actions: ['switch to a direct rtsp:// url'],
                last_error: 'rtsp_connect_failed',
                stream_url_scheme: 'ezopen',
                stream_url_kind: 'vendor_cloud',
                stream_vendor_hint: 'ezviz',
                stream_runtime_support: false,
                stream_self_check_summary: 'current url is not a directly supported video stream',
              },
            },
          },
        },
      },
      '启动失败',
    )

    expect(info.message).toBe('监控启动失败：当前地址不是可直接播放的视频流')
    expect(info.diagnostics.streamUrlScheme).toBe('ezopen')
    expect(info.diagnostics.streamRuntimeSupport).toBe(false)
  })
})
