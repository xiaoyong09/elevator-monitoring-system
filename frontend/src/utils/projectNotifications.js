export function notificationDuration(value) {
  if (value == null || !Number.isFinite(Number(value)) || Number(value) < 0) return '—'
  return Number(value) < 1000 ? `${Math.round(Number(value))}毫秒` : `${(Number(value) / 1000).toFixed(2)}秒`
}
export function notificationTime(value) {
  return Number(value) > 0 ? new Date(Number(value) * 1000).toLocaleString('zh-CN', { hour12: false }) : '—'
}
export function notificationReadiness(status) {
  if (!status) return '尚未预检'
  if (status.ready_for_attempt && status.all_recipients_ready) return '本地配置已就绪，手机送达待实测'
  if (status.ready_for_attempt) return '部分人员可发送，其余成员绑定待完善'
  return '尚未具备完整发送条件'
}
export const workerLabels = { healthy: '运行正常', degraded: '运行异常，请检查', stopped: '已停止', not_started: '未启动' }
export const receiptProgressLabels = {
  confirmed: '该人员已确认', out_of_scope: '当前不在接收范围', receipt_complete: '已满足确认要求',
  waiting_delivery: '等待消息发送', waiting_confirmation: '等待人员确认', reminder_due: '已到催确认时间',
  reminder_sending: '催确认已排队或发送中', reminder_exhausted: '提醒次数已用完，请人工跟进',
  delivery_unknown: '发送结果未知，请人工核查', delivery_failed: '发送失败，请人工跟进',
  delivery_blocked: '发送配置不完整', not_queued: '尚未生成发送任务', no_recipient: '没有有效接收人',
  stopped: '处置中或已停止催确认', simulation: '办公室模拟，不发送消息', legacy: '历史记录，请人工跟进', disabled: '催确认已关闭',
}
export const followupLabels = {
  ...receiptProgressLabels, confirmed_unclaimed: '已确认但无人接单', claim_overdue: '超过60秒无人接单',
  claimant_unavailable: '接单人已停用或撤权，请转派', awaiting_review: '等待主管复核',
  assignment_delivery_failed: '转派通知未成功，请人工联系', assignment_delivery_unknown: '转派通知结果未知，请核查',
  awaiting_claim: '待接单核查', in_progress: '处理中',
}
