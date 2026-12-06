export const voiceEvents = [
  { key: 'comfort', label: '试听困人安抚' },
  { key: 'trap_alarm', label: '模拟困人报警' },
  { key: 'trap_reminder', label: '试听后续提醒' },
  { key: 'door_block', label: '模拟挡门报警' },
  { key: 'door_obstruction', label: '模拟疑似关门受阻' },
  { key: 'smoking', label: '模拟吸烟语音提示' },
]

export const voiceJobStatus = {
  queued: '排队中', preparing: '预生成中', rendering: '准备音频', sending: '发送设备中',
  playing: '本机播放中', sent: '设备明确接受，听感待确认', played: '本机播放完成，听感待确认',
  ready: '音频已准备', failed: '失败', cancelled: '已取消', expired: '任务已过期',
  unconfirmed: '音频已尝试提交，设备结果未确认',
}

export function voiceTransportStageLabel(stage) {
  return ({preparing_payload:'准备编码数据',checking_channel:'查询对讲通道',opening_channel:'打开对讲通道',
    channel_open:'通道已打开',uploading:'向网络层提交音频',waiting_response_headers:'等待设备响应头',
    reading_response_body:'读取设备响应正文',device_acknowledged:'设备已明确接受'})[stage] || '阶段未记录'
}
export function voiceReasonLabel(reason) {
  return ({completed:'设备响应已完整接收',connection_incomplete:'设备连接信息不完整',audio_payload_invalid:'音频编码准备失败',
    channel_unavailable:'对讲通道未能打开',unsupported_audio_codec:'设备音频编码或采样率不支持',device_rejected:'设备拒绝请求',
    response_headers_timeout:'等待响应头超时',response_body_timeout:'响应正文未能完整读取',upload_timeout:'音频提交超时',
    connection_failed:'设备连接失败',connection_timeout:'设备连接超时',protocol_error:'连接中断或协议错误',
    response_too_large:'设备响应超出读取上限',deadline_before_upload:'音频提交前已达时限',
    deadline_after_audio_started:'音频提交后已达时限，结果未确认',cancelled:'任务已取消',transport_failed:'投递链路异常',
    response_incomplete:'设备响应不完整',device_acknowledged:'设备明确接受',device_response_unconfirmed:'设备结果未确认',
    device_delivery_failed:'设备投递失败',audio_prepared:'音频已准备',local_playback_finished:'后端电脑播放结束'})[reason] || '原因未记录'
}
export function voiceNetworkConclusion(job) {
  const trace = job.transport || {}
  if (job.prepare) return '仅预生成，没有投递或播放。'
  if (job.status === 'unconfirmed') {
    if (trace.upload_complete) return '音频已完整提交给网络层，设备结果未确认；不要据此自动重播。'
    return '音频可能已部分提交，设备结果未确认；不能认定无声，也不要自动重播。'
  }
  if (job.status === 'expired') return trace.schema_version
    ? '在音频提交前达到时限。'
    : '旧记录未保留完整上传阶段，不能仅凭过期状态判断设备是否出声。'
  if (job.status === 'cancelled') return trace.audio_submission_started
    ? '任务已取消，设备可能已播放部分内容；请结合人工听感。' : '任务已取消。'
  if (job.status === 'sent') return '设备已明确接受请求，实际出声、完整性和音质仍需人工确认。'
  if (job.status === 'failed') return `投递未成功：${voiceReasonLabel(job.status_reason || trace.reason_code)}。`
  if (job.status === 'played') return '后端电脑播放已结束，实际听感仍需人工确认。'
  return voiceTransportStageLabel(trace.stage)
}
export function voiceTransportFacts(job) {
  const t = job.transport || {}
  if (!t.schema_version) return []
  const measured = value => value == null ? '—' : formatVoiceMs(value)
  return [
    {label:'当前或最后阶段',value:voiceTransportStageLabel(t.stage)},
    {label:'网络层音频提交',value:`${t.bytes_offered ?? 0} / ${t.payload_bytes ?? '—'} 字节${t.upload_complete ? ' · 完整提交' : ''}`},
    {label:'开始提交',value:measured(t.upload_started_ms)},
    {label:'提交结束',value:measured(t.upload_completed_ms)},
    {label:'设备响应头',value:t.response_headers_received ? `HTTP ${t.http_status} · ${measured(t.response_headers_ms)}` : '尚未收到'},
    {label:'设备响应正文',value:`${t.response_body_bytes ?? 0} 字节 · ${t.response_body_complete ? '已完整接收' : '未完整接收'}`},
    {label:'会话关闭',value:t.close_started_ms == null ? '尚未尝试' : t.close_succeeded ? `设备已确认 · ${measured(t.close_completed_ms)}` : '设备未确认关闭'},
  ]
}
export function formatVoiceMs(value) {
  return value == null || !Number.isFinite(Number(value)) ? '—' : `${Number(value).toFixed(0)} ms`
}
export function canConfirmVoice(job) {
  return !job.prepare && ['sent', 'played', 'failed', 'cancelled', 'expired', 'unconfirmed'].includes(job.status)
}
export function voiceConclusion(job) {
  if (job.audible_confirmed === true && job.playback_complete === false) return '人工确认听到，但播放不完整，未通过'
  if (job.audible_confirmed === true && job.playback_complete === true) return '人工确认完整听到，音质另行核对'
  if (job.audible_confirmed === true) return '人工确认听到'
  if (job.audible_confirmed === false) return '人工确认未听到'
  if (job.response_uncertain) return '设备响应超时，发送结果不确定，需人工确认'
  if (job.prepare) return '预生成只准备音频，不播放'
  return job.target === 'camera_speaker' ? '需要在摄像机旁确认声音' : '声音来自后端电脑，不是浏览器或摄像机'
}
