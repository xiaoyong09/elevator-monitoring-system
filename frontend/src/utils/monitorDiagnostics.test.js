import { describe, expect, it } from 'vitest'
import {
  buildMonitorOfflineViewModel,
  deriveMonitorHealthViewModel,
  extractMonitorErrorInfo,
  formatAIVisionTargets,
  formatAIVisionTracking,
  normalizeMonitorDiagnosticsPayload,
} from './monitorDiagnostics'

describe('deriveMonitorHealthViewModel', () => {
  it('separates raw count spikes from the stable visible-person estimate', () => {
    const result = normalizeMonitorDiagnosticsPayload({ai_vision:{person_count:2,
      reviewed_person_count:1,count_candidate:2,count_review_pending:true},
      running_readiness:{status:'unavailable',digit_ocr_implemented:false}})
    const text = formatAIVisionTargets(result.aiVision)
    expect(text).toContain('稳定估计 1 人')
    expect(text).toContain('人数变化待确认')
    expect(text).toContain('检出 2 人')
    expect(result.runningReadiness.digit_ocr_implemented).toBe(false)
  })
  it('marks a connected running monitor as healthy', () => {
    const result = deriveMonitorHealthViewModel({
      elevatorId: 'E-1',
      elevatorName: '1号梯',
      monitorPresent: true,
      isRunning: true,
      isConnected: true,
      latestFrameAvailable: true,
      lastError: '',
      readFailures: 0,
      fps: 12,
      summary: '监控正常',
      suggestedActions: [],
    })

    expect(result.healthLevel).toBe('healthy')
    expect(result.healthTitle).toBe('监控正常')
    expect(result.evidenceReady).toBe(true)
    expect(result.primaryAction.key).toBe('refresh-diagnostics')
  })

  it('marks a disconnected running monitor as critical', () => {
    const result = deriveMonitorHealthViewModel({
      elevatorId: 'E-2',
      elevatorName: '2号梯',
      monitorPresent: true,
      isRunning: true,
      isConnected: false,
      latestFrameAvailable: false,
      lastError: 'stream disconnected',
      readFailures: 5,
      fps: 0,
      summary: '无法读取视频流',
      suggestedActions: ['检查 RTSP 地址'],
    })

    expect(result.healthLevel).toBe('critical')
    expect(result.blockingReason).toContain('视频流已断开')
    expect(result.evidenceReady).toBe(false)
    expect(result.primaryAction.key).toBe('view-diagnostics')
  })

  it('marks an unstarted monitor as attention and suggests start-monitor', () => {
    const result = deriveMonitorHealthViewModel({
      elevatorId: 'E-3',
      elevatorName: '3号梯',
      monitorPresent: true,
      isRunning: false,
      isConnected: false,
      latestFrameAvailable: false,
      lastError: '',
      readFailures: 0,
      fps: 0,
      summary: '监控未启动',
      suggestedActions: [],
    })

    expect(result.healthLevel).toBe('attention')
    expect(result.primaryAction.key).toBe('start-monitor')
  })

  it('marks snapshot unavailable as critical and evidence not ready', () => {
    const result = deriveMonitorHealthViewModel({
      elevatorId: 'E-4',
      elevatorName: '4号梯',
      monitorPresent: true,
      isRunning: true,
      isConnected: true,
      latestFrameAvailable: false,
      lastError: '',
      readFailures: 0,
      fps: 0,
      summary: '最新画面不可用',
      suggestedActions: ['刷新诊断'],
    })

    expect(result.healthLevel).toBe('critical')
    expect(result.healthTitle).toBe('暂无可用画面/监控未产出首帧')
    expect(result.evidenceReady).toBe(false)
    expect(result.primaryAction.key).toBe('refresh-diagnostics')
  })

  it('marks waiting_for_frame as attention while startup is warming up', () => {
    const result = deriveMonitorHealthViewModel({
      elevatorId: 'E-5',
      elevatorName: '5号梯',
      monitorPresent: true,
      isRunning: true,
      isConnected: true,
      latestFrameAvailable: false,
      lastError: '',
      streamState: 'waiting_for_frame',
      readFailures: 0,
      fps: 0,
      summary: '首帧尚未到达',
      suggestedActions: ['刷新诊断'],
    })

    expect(result.healthLevel).toBe('attention')
    expect(result.healthTitle).toBe('暂无可用画面/监控未产出首帧')
    expect(result.evidenceReady).toBe(false)
    expect(result.primaryAction.key).toBe('refresh-diagnostics')
  })

  it('marks reconnecting as critical until fresh frames recover', () => {
    const result = deriveMonitorHealthViewModel({
      elevatorId: 'E-6',
      elevatorName: '6号梯',
      monitorPresent: true,
      isRunning: true,
      isConnected: false,
      latestFrameAvailable: false,
      lastError: 'frame_read_failed',
      streamState: 'reconnecting',
      readFailures: 4,
      fps: 0,
      summary: '视频流正在重连',
      suggestedActions: ['刷新诊断'],
    })

    expect(result.healthLevel).toBe('critical')
    expect(result.blockingReason).toContain('读帧失败')
  })

  it('marks frozen_suspected as attention while keeping evidence available', () => {
    const result = deriveMonitorHealthViewModel({
      elevatorId: 'E-7',
      elevatorName: '7号梯',
      monitorPresent: true,
      isRunning: true,
      isConnected: true,
      latestFrameAvailable: true,
      lastError: '',
      streamState: 'frozen_suspected',
      frozenFrameSuspected: true,
      frameRepeatCount: 180,
      frameRepeatSeconds: 32,
      readFailures: 0,
      fps: 12,
      summary: '画面疑似卡帧',
      suggestedActions: ['刷新诊断'],
    })

    expect(result.healthLevel).toBe('attention')
    expect(result.healthTitle).toBe('画面疑似卡帧')
    expect(result.evidenceReady).toBe(true)
    expect(result.primaryAction.key).toBe('refresh-diagnostics')
  })

  it('supports unknown diagnostics with a safe fallback action', () => {
    const result = deriveMonitorHealthViewModel(null, {
      defaultAction: 'view-diagnostics',
    })

    expect(result.healthLevel).toBe('unknown')
    expect(result.primaryAction.key).toBe('view-diagnostics')
  })

  it('normalizes diagnostics payload and derives a config-friendly action', () => {
    const diagnostics = normalizeMonitorDiagnosticsPayload({
      elevator_id: 'E-5',
      elevator_name: '5号梯',
      elevator_exists: true,
      monitor_present: true,
      is_running: false,
      is_connected: false,
      latest_frame_available: false,
      stream_state: 'waiting_for_frame',
      last_frame_age_seconds: null,
      reconnect_attempts: 0,
      summary: '请先启动监控并确认抓拍可用',
      suggested_actions: ['启动监控', '刷新诊断'],
      last_error: 'monitor not started',
      read_failures: 0,
      fps: 0,
    })
    const result = deriveMonitorHealthViewModel(diagnostics)

    expect(result.healthLevel).toBe('critical')
    expect(result.primaryAction.key).toBe('start-monitor')
    expect(result.secondaryActions.some((action) => action.key === 'refresh-diagnostics')).toBe(true)
    expect(diagnostics.streamState).toBe('waiting_for_frame')
    expect(diagnostics.reconnectAttempts).toBe(0)
  })

  it('normalizes frozen frame diagnostics fields from the backend payload', () => {
    const diagnostics = normalizeMonitorDiagnosticsPayload({
      elevator_id: 'E-8',
      elevator_name: '8号梯',
      elevator_exists: true,
      monitor_present: true,
      is_running: true,
      is_connected: true,
      latest_frame_available: true,
      stream_state: 'frozen_suspected',
      summary: '画面疑似卡帧',
      suggested_actions: ['刷新诊断'],
      last_error: '',
      read_failures: 0,
      fps: 15,
      frozen_frame_suspected: true,
      frame_repeat_count: 240,
      frame_repeat_seconds: 45.5,
    })

    expect(diagnostics.streamState).toBe('frozen_suspected')
    expect(diagnostics.frozenFrameSuspected).toBe(true)
    expect(diagnostics.frameRepeatCount).toBe(240)
    expect(diagnostics.frameRepeatSeconds).toBe(45.5)
  })

  it('normalizes AI vision target tracking fields from backend payloads', () => {
    const diagnostics = normalizeMonitorDiagnosticsPayload({
      elevator_id: 'E-AI',
      elevator_name: 'AI 梯',
      elevator_exists: true,
      monitor_present: true,
      is_running: true,
      is_connected: true,
      latest_frame_available: true,
      ai_vision: {
        enabled: true,
        backend: 'ultralytics_yolo',
        status: 'inferred',
        state: 'person',
        confidence: 0.91,
        target_count: 1,
        person_count: 1,
        object_count: 2,
        object_labels: ['backpack', 'suitcase'],
        max_dwell_seconds: 8.5,
        inference_ms: 18.2,
        detections: [
          {
            label: 'person',
            confidence: 0.91,
            track_id: 7,
            dwell_seconds: 8.5,
          },
        ],
      },
    })

    expect(diagnostics.aiVision.personCount).toBe(1)
    expect(diagnostics.aiVision.objectCount).toBe(2)
    expect(diagnostics.aiVision.objectLabels).toEqual(['backpack', 'suitcase'])
    expect(diagnostics.aiVision.maxDwellSeconds).toBe(8.5)
    expect(diagnostics.aiVision.detections[0].trackId).toBe(7)
    expect(diagnostics.aiVision.detections[0].dwellSeconds).toBe(8.5)
    expect(formatAIVisionTargets(diagnostics.aiVision)).toContain('1 人')
    expect(formatAIVisionTargets(diagnostics.aiVision)).toContain('2 件物品')
    expect(formatAIVisionTracking(diagnostics.aiVision)).toBe('#7 停留 8.5 秒')
  })

  it('builds a field-debug offline view model from recent diagnostics', () => {
    const diagnostics = normalizeMonitorDiagnosticsPayload({
      elevator_id: 'E-9',
      elevator_name: '9号梯',
      elevator_exists: true,
      monitor_present: true,
      is_running: true,
      is_connected: false,
      latest_frame_available: false,
      stream_state: 'reconnecting',
      stream_url_scheme: 'ezopen',
      stream_url_kind: 'vendor_cloud',
      stream_vendor_hint: 'ezviz',
      stream_runtime_support: false,
      last_error: 'frame_read_failed',
      read_failures: 8,
      reconnect_attempts: 3,
      fps: 0,
      summary: '视频流正在重连',
      suggested_actions: ['刷新诊断', '切换为可直接访问的 RTSP 地址'],
    })

    const viewModel = buildMonitorOfflineViewModel({
      elevator: {
        id: 'E-9',
        name: '9号梯',
        is_online: false,
        rtsp_url: 'ezopen://camera/live',
        camera_vendor: 'hikvision',
      },
      diagnostics,
    })

    expect(viewModel.badgeLabel).toBe('最近诊断')
    expect(viewModel.healthLevel).toBe('critical')
    expect(viewModel.factItems).toHaveLength(3)
    expect(viewModel.factItems.some((item) => item.label === '取流连接' && item.value === '未连接')).toBe(true)
    expect(viewModel.factItems.some((item) => item.label === '帧率')).toBe(false)
    expect(viewModel.streamRows.map((item) => item.label)).toEqual(['取流状态', '阻断原因', '协议支持'])
    expect(viewModel.streamRows.some((item) => item.label === '阻断原因' && item.value === '读帧失败')).toBe(true)
    expect(viewModel.streamRows.some((item) => item.label === '协议支持' && item.value.includes('运行环境不支持'))).toBe(true)
    expect(viewModel.suggestedActions).toEqual(['刷新诊断', '切换为可直接访问的视频流地址'])
    expect(viewModel.differenceHints.some((hint) => hint.includes('厂商提示不同'))).toBe(true)
    expect(viewModel.differenceHints.some((hint) => hint.includes('运行环境不支持'))).toBe(true)
  })

  it('keeps offline wall useful before diagnostics are available', () => {
    const viewModel = buildMonitorOfflineViewModel({
      elevator: {
        id: 'E-10',
        name: '10号梯',
        is_online: false,
        rtsp_url: '',
      },
      diagnostics: null,
    })

    expect(viewModel.hasDiagnostics).toBe(false)
    expect(viewModel.title).toBe('现场联调离线态')
    expect(viewModel.actionItems[0].key).toBe('start-monitor')
    expect(viewModel.factItems).toHaveLength(3)
    expect(viewModel.streamRows.map((item) => item.label)).toEqual(['取流状态', '阻断原因', '协议支持'])
    expect(viewModel.differenceHints).toContain('设备台账未配置视频流地址，现场需要先补齐取流地址。')
  })

  it('uses structured monitor error codes when the transport message is generic', () => {
    const result = extractMonitorErrorInfo({
      response: {
        data: {
          detail: {
            code: 'calibration_samples_insufficient',
            message: 'Request failed with status code 400',
            diagnostics: {
              latest_frame_available: true,
              is_running: true,
              is_connected: true,
              summary: '监控运行正常',
            },
          },
        },
      },
    }, '自动校准失败')

    expect(result.message).toBe('校准采样帧不足，请保持监控运行并等待画面稳定后重试')
  })
})

describe('extractMonitorErrorInfo calibration persistence failures', () => {
  it('uses a clear message when calibration results cannot be persisted', () => {
    const result = extractMonitorErrorInfo({
      response: {
        data: {
          detail: {
            code: 'calibration_persist_failed',
            message: 'Calibration result save failed; please check backend logs and database health',
            diagnostics: {
              latest_frame_available: true,
              is_running: true,
              is_connected: true,
              last_error: 'calibration_persist_failed',
            },
          },
        },
      },
    }, '\u81ea\u52a8\u6821\u51c6\u5931\u8d25')

    expect(result.message).toBe('\u81ea\u52a8\u6821\u51c6\u7ed3\u679c\u4fdd\u5b58\u5931\u8d25\uff0c\u8bf7\u68c0\u67e5\u540e\u7aef\u65e5\u5fd7\u6216\u6570\u636e\u5e93\u72b6\u6001\u540e\u91cd\u8bd5')
  })
})
