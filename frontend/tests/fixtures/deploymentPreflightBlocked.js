const sampleElevators = [
  {
    id: 'ef7d9df1-cec2-41d2-822a-3b80513d8154',
    name: '2栋1单元',
    location: '轿厢位置',
  },
  {
    id: '8c53f9d2-2d1b-4449-90fd-41f3f1c7b902',
    name: '一栋1单元',
    location: '轿厢',
  },
  {
    id: '4f74b211-b802-4068-bc60-7f5e1e48d203',
    name: '3栋2单元',
    location: '轿厢',
  },
]

export const blockedDeploymentPreflightFixture = {
  base_url: 'http://127.0.0.1:8000',
  started_at: '2026-06-12T17:42:30',
  result: 'FAIL',
  readiness: {
    overall_status: 'fail',
    blocking_count: 3,
    warning_count: 1,
    pass_count: 4,
    checks: [
      {
        key: 'voice_delivery',
        status: 'warn',
        summary: 'camera-side talkback vendor is unknown for 3 elevators',
      },
    ],
    elevator_summary: {
      total: 3,
      missing_rtsp_count: 0,
      missing_assignee_count: 3,
      missing_calibration_count: 3,
      vendor_unknown_count: 3,
      audio_undeclared_count: 3,
    },
    release_blocker_card: {
      ready: false,
      status: 'blocked',
      title: '发布前阻断检查',
      blocking_count: 3,
      issue_count: 3,
      primary_action: {
        label: '处理设备台账',
        route: '/elevators',
      },
      items: [
        {
          key: 'missing_assignee',
          label: '缺失责任人',
          count: 3,
          tone: 'red',
          message: '这些电梯还不能形成工单派发和现场响应闭环。',
          affected_elevators: sampleElevators.map((e) => ({ ...e, target_route: '/elevators' })),
          action: { label: '绑定责任人', route: '/elevators' },
        },
        {
          key: 'missing_calibration',
          label: '缺失自动校准',
          count: 3,
          tone: 'red',
          message: '这些电梯还没有形成现场阈值和门状态基线。',
          affected_elevators: sampleElevators.map((e) => ({
            ...e,
            target_route: `/elevators/${e.id}/config`,
          })),
          action: {
            label: '打开校准页',
            route: '/elevators/ef7d9df1-cec2-41d2-822a-3b80513d8154/config',
          },
        },
        {
          key: 'vendor_unknown',
          label: '厂商未识别',
          count: 3,
          tone: 'red',
          message: '摄像机厂商/型号未确认，语音外放和协议分流不能作为交付承诺。',
          affected_elevators: sampleElevators.map((e) => ({
            ...e,
            target_route: `/elevators/${e.id}`,
          })),
          action: {
            label: '补厂商信息',
            route: '/elevators/ef7d9df1-cec2-41d2-822a-3b80513d8154',
          },
        },
      ],
    },
  },
}

export default blockedDeploymentPreflightFixture
