import axios from 'axios'

// Staff credentials stay in HttpOnly cookies. Never read the desktop token.
export const mobileApi = axios.create({ baseURL: '/api/access', timeout: 12000 })
let csrf = ''
export function setStaffCsrf(value) { csrf = String(value || '') }
mobileApi.interceptors.request.use((config) => {
  if (!['get', 'head', 'options'].includes((config.method || 'get').toLowerCase())) {
    config.headers['X-Staff-CSRF'] = csrf
  }
  return config
})

export const caseLabels = { waiting: '待接单', accepted: '已接单', arrived: '已到场', resolved: '待复核', closed: '已关闭', legacy_handling: '后台处理中' }
export const alarmLabels = { trap: '疑似困人', door_block: '疑似挡门', door_cycle: '门异常', ebike: '电动车入梯', offline: '设备离线', temperature: '温度异常', speed: '速度异常', other: '其他异常' }
export const notificationLabels = { queued: '等待发送', sending: '发送中', retry: '等待重试', blocked: '配置待完善', failed: '发送失败', uncertain: '发送结果待核查', provider_accepted: '企业微信平台已接收', cancelled: '已取消', redispatched: '已重新分派通知' }
export const priorityLabels = { p1: 'P1紧急', p2: 'P2重要', p3: 'P3一般' }
export function notificationKindLabel(kind = '') {
  return kind.startsWith('case_assignment:') ? '任务转派通知' : kind.startsWith('receipt_reminder:') ? `未确认提醒 · 第${kind.split(':')[1]}次` : kind === 'escalation' ? '未接单升级提醒' : '首次通知'
}
export function caseActions(item, role, userId) {
  if (!item || !role || role === 'viewer') return []
  const state = item.case_state
  if (state === 'waiting') return ['accept']
  const mayHandle = role === 'manager' || item.claimant_id === userId
  if (state === 'accepted' && mayHandle) return ['arrive']
  if (state === 'arrived' && mayHandle) return ['resolve']
  if (state === 'resolved' && role === 'manager') return ['close']
  return []
}

const errors = {
  invalid_staff_credentials: '账号或密码不正确', login_rate_limited: '登录尝试过多，请15分钟后重试',
  staff_login_required: '登录已失效，请重新登录', resource_not_found: '记录不存在或您没有查看权限',
  case_changed_refresh: '其他人员已更新记录，已为您刷新', case_claimed_by_other: '此报警已由其他人员接单',
  resolution_note_required: '请填写处理结果或复核意见', invalid_case_transition: '当前状态已变化，请刷新后操作',
  project_action_forbidden: '当前账号没有此操作权限', manager_review_required: '请项目主管复核',
  legacy_alarm_already_handled: '该报警已在后台处理，请联系项目主管',
  configure_owner_token_before_enrollment: '请先在系统配置中开启登录并设置管理员口令',
  username_exists: '账号已存在', password_length_12_to_128: '密码须为12至128个字符',
  assign_on_duty_recipient_before_redispatch: '请先配置本项目的当班接收人员',
  provider_identity_already_bound: '此企业微信成员已绑定其他员工',
  office_test_project_required: '请先选择办公室测试项目',
  simulation_device_conflict: '模拟设备标识存在冲突，请联系管理员核查',
  transfer_reason_required: '请填写任务转派原因', case_not_transferable: '此任务当前状态不支持转派，请刷新',
  case_already_assigned_to_employee: '该人员已经是当前接单人', transfer_target_not_authorized: '目标人员没有本项目处置权限或账号已停用',
}
export function staffError(error) {
  const detail = error?.response?.data?.detail
  if (error?.response?.status === 401) return errors[detail] || errors.staff_login_required
  return errors[detail] || (error?.response?.status === 403 ? '没有操作权限，请重新登录或联系管理员' : error?.response?.status === 422 ? '请检查填写内容及长度要求' : '请求未完成，请检查网络并刷新')
}

// A response from a previous project/session must never enter the current view.
export function createScopeGate() {
  let version = 0
  return { reset: () => ++version, current: () => version, matches: (value) => value === version }
}
