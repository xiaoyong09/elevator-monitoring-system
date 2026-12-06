import { describe, expect, it } from 'vitest'

import { buildElevatorConfigUpdatePayload } from './elevatorConfigPayload'

describe('buildElevatorConfigUpdatePayload', () => {
  it('keeps save payload limited to stable config and ROI fields', () => {
    const payload = buildElevatorConfigUpdatePayload({
      id: 'elevator-1',
      name: '1 号梯',
      rtsp_url: 'rtsp://camera/live',
      camera_vendor: 'hikvision',
      config: {
        suspect_threshold: 180,
        tip_notification_time: 60,
        door_block_time: 90,
        door_stable_time: 3,
        door_variance_threshold: 640,
        flow_threshold: 0.5,
        floor_display_stable_stop_seconds: 3.5,
        consecutive_frames: 4,
        door_cycle_window_seconds: 120,
        door_cycle_count_threshold: 3,
        door_cycle_cooldown: 180,
        unsupported_field: 'ignore-me',
      },
      rois: [
        {
          id: 'roi-1',
          type: 'door',
          name: '门缝',
          x: 10,
          y: 12,
          width: 22,
          height: 30,
          frame_width: 1280,
          frame_height: 720,
          color: '#00ff00',
        },
        {
          id: 'roi-2',
          type: 'floor_display',
          name: '楼层显示区',
          x: 100,
          y: 20,
          width: 80,
          height: 40,
          frame_width: 1280,
          frame_height: 720,
        },
      ],
    })

    expect(payload).toEqual({
      config: {
        suspect_threshold: 180,
        tip_notification_time: 60,
        door_block_time: 90,
        door_stable_time: 3,
        door_variance_threshold: 640,
        flow_threshold: 0.5,
        floor_display_stable_stop_seconds: 3.5,
        consecutive_frames: 4,
        door_cycle_window_seconds: 120,
        door_cycle_count_threshold: 3,
        door_cycle_cooldown: 180,
      },
      rois: [
        {
          type: 'door',
          name: '门缝',
          x: 10,
          y: 12,
          width: 22,
          height: 30,
          frame_width: 1280,
          frame_height: 720,
        },
        {
          type: 'floor_display',
          name: '楼层显示区',
          x: 100,
          y: 20,
          width: 80,
          height: 40,
          frame_width: 1280,
          frame_height: 720,
        },
      ],
    })
  })
})
