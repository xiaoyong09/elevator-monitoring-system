export function hasLatinText(value = '') {
  return /[A-Za-z]/.test(String(value || ''))
}

export function normalizeDisplayText(value = '') {
  return String(value ?? '').trim()
}

export function buildStableNumericCode(value = '', digits = 6) {
  const text = normalizeDisplayText(value)
  if (!text) {
    return ''.padStart(digits, '0')
  }

  let hash = 0
  for (let index = 0; index < text.length; index += 1) {
    hash = ((hash * 31) + text.charCodeAt(index)) >>> 0
  }

  return String(hash % (10 ** digits)).padStart(digits, '0')
}

export function formatBusinessCode(value = '', prefix = '编号') {
  const text = normalizeDisplayText(value)
  if (!text) {
    return '-'
  }
  if (hasLatinText(text)) {
    return `${prefix}${buildStableNumericCode(text)}`
  }
  return text
}

export function formatEntityName(value = '', prefix = '对象') {
  const text = normalizeDisplayText(value)
  if (!text) {
    return '-'
  }
  const localized = localizeFreeText(text, '')
  if (localized && !hasLatinText(localized)) {
    return localized
  }
  if (hasLatinText(text)) {
    return `${prefix}${buildStableNumericCode(text, 4)}`
  }
  return text
}

export function maskTechnicalValue(value = '', presentLabel = '已配置', emptyLabel = '未配置') {
  return normalizeDisplayText(value) ? presentLabel : emptyLabel
}

const STATUS_LABELS = {
  pending: '待处理',
  handling: '处理中',
  resolved: '已解决',
  closed: '已关闭',
  open: '待闭环',
  notified: '已通知',
  success: '成功',
  failed: '失败',
  failure: '失败',
  error: '异常',
  warning: '提醒',
  running: '运行中',
  idle: '空闲',
  offline: '离线',
  alarm: '报警',
  suspect: '疑似异常',
  trap: '困人报警',
  door_block: '挡门报警',
  door_cycle: '频繁开关门',
  ebike: '电动车入梯',
  system: '系统报警',
  other: '其他',
  missing_assignee: '尚未配置责任人',
  missing_openid: '责任人缺少微信接收标识',
  openid_not_ready: '接收人未就绪',
  wechat_disabled: '公众号推送未启用',
  wechat_not_configured: '公众号模板消息未完成配置',
  wechat_service_unavailable: '公众号推送服务不可用',
  delivery_failed: '投递失败',
  camera_delivery_failed: '摄像机外放失败',
  latest_frame_unavailable: '最新画面不可用',
}

const FIELD_LABELS = {
  id: '编号',
  name: '名称',
  status: '状态',
  state: '状态',
  notes: '备注',
  message_status: '推送状态',
  message_error: '推送异常',
  message_id: '消息编号',
  assignee_id: '责任人',
  assignee_name: '责任人',
  from_status: '原状态',
  to_status: '新状态',
  rtsp_url: '视频流地址',
  camera_ip: '摄像机地址',
  camera_vendor: '摄像机厂商',
  camera_model: '摄像机型号',
  alarm_id: '报警编号',
  work_order_id: '工单编号',
  elevator_id: '电梯编号',
  elevator_name: '电梯',
  resource_id: '资源编号',
  resource_name: '资源名称',
  enable_push: '启用推送',
  operator_token: '操作令牌',
  default_suspect_threshold: '困人阈值',
  default_tip_time: '提示音时间',
  default_door_block_time: '挡门超时',
  default_door_stable_time: '门稳定时间',
  default_door_variance: '门方差阈值',
  default_flow_threshold: '光流阈值',
  floor_display_stable_stop_seconds: '楼显判停时间',
}

const VENDOR_LABELS = {
  hikvision: '海康威视',
  dahua: '大华',
  ezviz: '萤石云',
  uniview: '宇视',
}

const TEXT_REPLACEMENTS = [
  [/Synthetic pilot smoke alarm for Pilot Lobby Updated/gi, '现场演练烟雾告警'],
  [/pilot smoke alarm/gi, '烟雾演练告警'],
  [/Pilot Lobby Updated/gi, '试点大堂'],
  [/Pilot Lobby/gi, '试点大堂'],
  [/(^|\s)A(?=\s*[栋楼座单元])/gi, '$1甲'],
  [/(^|\s)B(?=\s*[栋楼座单元])/gi, '$1乙'],
  [/(^|\s)C(?=\s*[栋楼座单元])/gi, '$1丙'],
  [/(^|\s)D(?=\s*[栋楼座单元])/gi, '$1丁'],
  [/Alarm Package/gi, '告警证据包'],
  [/Ezviz/gi, '萤石云'],
  [/Hikvision/gi, '海康威视'],
  [/Dahua/gi, '大华'],
  [/OpenID/gi, '微信接收标识'],
  [/openid/gi, '微信接收标识'],
  [/RTSP/gi, '视频流'],
  [/NVR/gi, '硬盘录像机'],
  [/SDK/gi, '厂商接口'],
  [/JSON/gi, '数据文件'],
  [/Markdown/gi, '验收报告'],
  [/default/gi, '默认清单'],
  [/testclient/gi, '测试客户端'],
  [/localhost/gi, '本机'],
  [/failed/gi, '失败'],
  [/success/gi, '成功'],
]

export function localizeStatusCode(value = '', fallback = '状态待确认') {
  const text = normalizeDisplayText(value)
  if (!text) {
    return '-'
  }
  if (STATUS_LABELS[text]) {
    return STATUS_LABELS[text]
  }
  const normalized = text.toLowerCase()
  if (STATUS_LABELS[normalized]) {
    return STATUS_LABELS[normalized]
  }
  return hasLatinText(text) ? fallback : text
}

export function localizeFieldLabel(value = '') {
  const text = normalizeDisplayText(value)
  if (!text) {
    return '-'
  }
  return FIELD_LABELS[text] || (hasLatinText(text) ? '字段' : text)
}

export function localizeCameraVendor(value = '') {
  const text = normalizeDisplayText(value)
  if (!text) {
    return '-'
  }
  const normalized = text.toLowerCase()
  if (VENDOR_LABELS[normalized]) {
    return VENDOR_LABELS[normalized]
  }
  return hasLatinText(text) ? '现场摄像机厂商' : text
}

export function localizeFreeText(value = '', fallback = '现场记录') {
  let text = normalizeDisplayText(value)
  if (!text) {
    return '-'
  }

  TEXT_REPLACEMENTS.forEach(([pattern, replacement]) => {
    text = text.replace(pattern, replacement)
  })
  text = text
    .replaceAll('_', ' ')
    .replace(/\s+/g, ' ')
    .trim()

  return hasLatinText(text) ? fallback : text
}

export function formatFloorLabel(value = '') {
  const text = normalizeDisplayText(value)
  if (!text) {
    return '-'
  }
  const match = text.match(/^(\d+)\s*[Ff]$/)
  if (match) {
    return `${match[1]} 层`
  }
  return localizeFreeText(text, '楼层待补')
}

export function formatLocationLabel(value = '', fallback = '现场位置') {
  return localizeFreeText(value, fallback)
}

export function formatWechatReceiver(value = '') {
  return maskTechnicalValue(value, '已配置', '未配置')
}

export function formatMessageIdentifier(value = '') {
  return formatBusinessCode(value, '消息编号')
}

export function sanitizeChineseFilenameSegment(value = '', fallback = '文件') {
  const text = localizeFreeText(value, fallback)
  return String(text || fallback)
    .replace(/[^\d\u4e00-\u9fff-]+/gu, '-')
    .replace(/^-+|-+$/g, '')
    || fallback
}
